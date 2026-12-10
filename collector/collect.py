"""Etkinlik toplayıcı.  Kullanım:  python -m collector.collect

data/events_feed.json dosyasını günceller. Bir kaynak hata verirse o kaynağın
önceki (tarihi geçmemiş) etkinlikleri korunur ve diğer kaynaklarla devam edilir.
"""

import datetime
import json
import os
import re
import sys

from . import cinema, libraries
from .common import TR, Fetcher, today as today_tr, tr_lower
from .sources import PARSERS as BASE_PARSERS
from .stage import PARSERS as STAGE_PARSERS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FEED = os.path.join(ROOT, "data", "events_feed.json")
FEED_SOURCE = "kayseripulse-collector"
MAX_EVENTS = 500
PARSERS = {**BASE_PARSERS, **STAGE_PARSERS}


def load(path, default):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError:
        return default


def signature(item):
    name = re.sub(r"\W+", " ", tr_lower(item["name"])).strip()
    return name, item["event_date"], item.get("event_time", "")


def dedupe(events):
    """Aynı kaynak kimliği veya aynı ad+tarih+saat bir kez yer alır (ilk kaynak kazanır)."""
    ids, signatures, result = set(), set(), []
    for item in events:
        key = (item["source_key"], item["external_id"])
        if key in ids or signature(item) in signatures:
            continue
        ids.add(key)
        signatures.add(signature(item))
        result.append(item)
    return result


def dropped(old, new, today):
    """Tüm temsil listesi okunan bir oyunda artık görünmeyen gelecek temsil iptal edilmiş sayılır.
    (Tarih veya saat değişikliği de eskisini iptal eder, yenisini ekler.)"""
    series = {i["series"] for i in new if i.get("series")}
    present = {i["external_id"] for i in new}
    return [dict(i, status="cancelled", checked_at=today) for i in old
            if i.get("series") in series and i["external_id"] not in present and i.get("event_date", "") > today]


def collect(config, previous, parsers=PARSERS, today=None, fetcher=None, now=None):
    today = today or today_tr()
    fetcher = fetcher or Fetcher()
    now = now or datetime.datetime.now(TR).isoformat(timespec="seconds")
    old_events = {}
    for item in previous.get("events", []):
        old_events.setdefault(item.get("source_key"), []).append(item)
    old_sources = {s["key"]: s for s in previous.get("sources", [])}

    events, report = [], []

    for source in config["sources"]:
        if not source.get("enabled"):
            continue
        key = source["key"]
        entry = {"key": key, "name": source["name"], "url": source["url"], "ok": True,
                 "found": 0, "upcoming": 0, "error": None, "last_success": now}
        try:
            found = parsers[key](fetcher, today)
            upcoming = [dict(i, source_key=key, checked_at=today)
                        for i in found if not i.get("past") and i["event_date"] >= today]
            upcoming += dropped(old_events.get(key, []), upcoming, today)
            entry["found"] = len(found)
        except Exception as error:  # bir kaynağın hatası diğerlerini durdurmaz
            upcoming = [i for i in old_events.get(key, []) if i.get("event_date", "") >= today]
            entry.update(ok=False, error=f"{type(error).__name__}: {error}"[:300],
                         last_success=old_sources.get(key, {}).get("last_success"))
        entry["upcoming"] = len(upcoming)
        events.extend(upcoming)
        report.append(entry)

    events = sorted(dedupe(events), key=lambda i: (i["event_date"], i.get("event_time", ""), i["name"]))

    venues = cinema_section(load(os.path.join(ROOT, "config", "cinemas.json"), {}), today)
    venues, movies, cinema_report = cinema.build(
        venues, config.get("cinema_providers", []), previous, fetcher, today, now)

    books = []
    if config.get("libraries"):
        books, library_report = libraries.build(
            load(os.path.join(ROOT, "config", "libraries.json"), {}), previous, fetcher, today, now)
        cinema_report.append(library_report)

    return {
        "source": FEED_SOURCE,
        "version": 2,
        "generated_at": now,
        "sources": report + cinema_report,
        "events": events[:MAX_EVENTS],
        "cinemas": venues,
        "movies": movies,
        "libraries": books,
    }


def cinema_section(data, today):
    """Elle doğrulanan salonlar. Yalnızca kaynak bağlantılı, geçmemiş seanslar alınır."""
    result = []
    for cinema in data.get("cinemas", []):
        showtimes = [
            s for s in cinema.get("showtimes", [])
            if s.get("movie_title") and s.get("source_url", "").startswith("https://")
            and re.fullmatch(r"20\d\d-\d\d-\d\d", s.get("date", "")) and s["date"] >= today
            and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", s.get("time", ""))
        ]
        result.append(dict(cinema, showtimes=showtimes))
    return result


def main():
    config = load(os.path.join(ROOT, "config", "sources.json"), None)
    if not config:
        print("config/sources.json bulunamadı", file=sys.stderr)
        return 1

    feed = collect(config, load(FEED, {}))
    os.makedirs(os.path.dirname(FEED), exist_ok=True)
    temporary = FEED + ".tmp"
    with open(temporary, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(feed, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    os.replace(temporary, FEED)

    for source in feed["sources"]:
        state = "OK  " if source["ok"] else "HATA"
        print(f"{state} {source['key']}: {source['found']} bulundu, {source['upcoming']} yaklaşan"
              + ("" if source["ok"] else f" — {source['error']}"))
    shows = sum(len(c["showtimes"]) for c in feed["cinemas"])
    print(f"Toplam {len(feed['events'])} etkinlik, {len(feed['movies'])} film, {shows} seans yazıldı.")

    # Tüm kaynaklar başarısızsa iş akışı kırmızı görünsün.
    return 0 if any(s["ok"] for s in feed["sources"]) else 1


if __name__ == "__main__":
    sys.exit(main())
