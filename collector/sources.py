"""Kaynak ayrıştırıcıları.

Her fonksiyon (fetcher, today) alır ve sayfada bulduğu etkinlikleri döndürür.
Sayfada hiç kayıt bulunamazsa SourceError fırlatır (yapı değişmiş olabilir).
Geçmiş etkinlikler için ayrıntı sayfası istenmez; yalnızca tarihleri döner.
Kaynakta olmayan bilgi (fiyat, koordinat, saat) üretilmez.
"""

import json
import re
import urllib.parse

from .common import SourceError, clean, guess_category, is_cancelled, parse_tr_date

MAX_DETAILS = 30


def event(external_id, name, category, place, date, time, url, **extra):
    item = {
        "external_id": str(external_id),
        "name": name[:255],
        "category": category,
        "place": place[:255],
        "event_date": date,
        "source_url": url,
        "status": "cancelled" if is_cancelled(name) else "scheduled",
    }
    if time:
        item["event_time"] = time
    item.update({key: value for key, value in extra.items() if value not in (None, "")})
    return item


def require(found, what):
    if not found:
        raise SourceError(f"{what} sayfasında etkinlik bulunamadı; sayfa yapısı değişmiş olabilir")


def past_stub(external_id, date):
    return {"external_id": str(external_id), "event_date": date, "past": True}


# ---------- Erciyes Üniversitesi resmi etkinlik sayfası ----------

def erciyes(fetcher, today):
    base = "https://www.erciyes.edu.tr"
    page = fetcher.get(base + "/tr/etkinlikler")
    blocks = re.findall(r'(?s)<a href="(/tr/etkinlik-detay/[^"]+/(\d+))"[^>]*>(.*?)</a>', page)
    require(blocks, "Erciyes Üniversitesi")
    items, seen = [], set()

    for path, number, body in blocks:
        date, clock = parse_tr_date(clean(body))
        # Başlık liste kartından alınır; ayrıntı sayfasındaki menü metni karışmaz.
        heading = re.search(r'(?s)<div class="[^"]*fw7[^"]*">(.*?)</div>', body)
        if number in seen or not date or not heading:
            continue
        seen.add(number)
        if date < today or len(items) >= MAX_DETAILS:
            items.append(past_stub(number, date))
            continue

        url = base + urllib.parse.quote(path, safe="/%")
        detail = clean(fetcher.get(url))
        match = re.search(
            r"Düzenleyen : (?P<org>.{0,300}?) Adres : (?P<place>.{0,300}?) Başlama Tarihi : (?P<start>.{0,80}?) Bitiş Tarihi",
            detail,
        )
        if not match:
            raise SourceError(f"Ayrıntı sayfası okunamadı: {url}")
        title = clean(heading[1]).replace("''", '"')
        start_date, start_time = parse_tr_date(match["start"])
        items.append(event(
            number, title, guess_category(title, "Kulüpler"),
            match["place"].strip() or "Erciyes Üniversitesi",
            start_date or date, start_time or clock, url,
            organizer=match["org"].strip()[:255],
        ))
    require(items, "Erciyes Üniversitesi")
    return items


# ---------- ERÜ Yapay Zeka Kulübü (schema.org Event) ----------

def json_ld(page):
    for block in re.findall(r'(?s)<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page):
        try:
            data = json.loads(block, strict=False)
        except ValueError:
            continue
        for entry in data if isinstance(data, list) else [data]:
            if isinstance(entry, dict):
                yield entry


def eru_yapay_zeka(fetcher, today):
    base = "https://erciyesyapayzeka.com.tr"
    page = fetcher.get(base + "/etkinlikler")
    slugs = list(dict.fromkeys(re.findall(r'href="/etkinlik-detay\?slug=([A-Za-z0-9_-]+)"', page)))
    require(slugs, "ERÜ Yapay Zeka Kulübü")
    items = []

    for slug in slugs[:MAX_DETAILS]:
        url = f"{base}/etkinlik-detay?slug={slug}"
        data = next((d for d in json_ld(fetcher.get(url)) if str(d.get("@type", "")).endswith("Event")), None)
        if not data or not data.get("startDate") or not data.get("name"):
            continue
        start = str(data["startDate"])
        date = start[:10]
        if not re.fullmatch(r"20\d\d-\d\d-\d\d", date):
            continue
        if date < today:
            items.append(past_stub(slug, date))
            continue
        location = data.get("location") if isinstance(data.get("location"), dict) else {}
        online = "OnlineEventAttendanceMode" in str(data.get("eventAttendanceMode", ""))
        place = clean(str(location.get("name") or "")) or (
            "Çevrim içi" if online else "Erciyes Üniversitesi (mekan için kaynağa bakın)"
        )
        item = event(
            slug, clean(str(data["name"])), "Kulüpler", place, date,
            start[11:16] if "T" in start else None, url,
            description=clean(str(data.get("description") or ""), 2000),
            organizer="Erciyes Üniversitesi Yapay Zeka Kulübü",
        )
        if "EventCancelled" in str(data.get("eventStatus")) or "EventPostponed" in str(data.get("eventStatus")):
            item["status"] = "cancelled"
        items.append(item)
    return items


# ---------- Kayseri Büyükşehir Belediyesi ----------

def kayseri_buyuksehir(fetcher, today):
    base = "https://www.kayseri.bel.tr/"
    page = fetcher.get(base + "etkinlikler")
    boxes = page.split('<div class="event-item-box">')[1:]
    require(boxes, "Büyükşehir Belediyesi")
    items = []

    for box in boxes:
        date_block = re.search(r'(?s)<div class="event-item-date">(.*?)</div>', box)
        title = re.search(r'(?s)<h3 class="event-item-title">\s*<a href\s*=\s*"([^"]+)"\s*>(.*?)</a>', box)
        if not date_block or not title:
            continue
        date, _ = parse_tr_date(clean(date_block[1]))
        if not date:
            continue
        path, name = title[1], clean(title[2])
        slug = path.rstrip("/").split("/")[-1]
        lines = [clean(x) for x in re.findall(r'(?s)<div class="event-line-text">(.*?)</div>', box)]
        category = lines[0] if lines else ""
        if category == "E-Bülten":  # dergi yayını, etkinlik değil
            continue
        if date < today:
            items.append(past_stub(slug, date))
            continue
        location = lines[1] if len(lines) > 1 else ""
        # Bu alan bazen mekan yerine birim kısaltması içerir ("buyuksehir-belediyesi").
        if not location or re.fullmatch(r"[a-z0-9-]+", location):
            location = "Kayseri (mekan için kaynağa bakın)"
        time_block = re.search(r'(?s)<div class="event-item-time">(.*?)</div>', box)
        clock = re.search(r"\b([01]\d|2[0-3]):[0-5]\d\b", clean(time_block[1])) if time_block else None
        items.append(event(
            slug, name, guess_category(f"{category} {name}"), location, date,
            clock[0] if clock else None,
            urllib.parse.urljoin(base, urllib.parse.quote(path, safe="/%:")),
            organizer="Kayseri Büyükşehir Belediyesi",
        ))
    require(items, "Büyükşehir Belediyesi")
    return items


# ---------- Melikgazi Belediyesi ----------

def melikgazi(fetcher, today):
    base = "https://www.melikgazi.bel.tr"
    page = fetcher.get(base + "/etkinlikler")
    paths = list(dict.fromkeys(re.findall(r'href="(/etkinlik/[^"?#]+)"', page)))
    require(paths, "Melikgazi Belediyesi")
    items = []

    for path in paths[:MAX_DETAILS]:
        url = base + urllib.parse.quote(path, safe="/%")
        detail = fetcher.get(url)
        title = re.search(r'(?s)<div class="fs25 renk1[^"]*">(.*?)</div>', detail)
        when = re.search(r'(?s)<div class="uk-text-ablue uk-text-italic[^"]*">(.*?)</div>', detail)
        if not title or not when:
            continue
        date, clock = parse_tr_date(clean(when[1]))
        if not date:
            continue
        slug = path.split("/")[-1]
        if date < today:
            items.append(past_stub(slug, date))
            continue
        name = clean(title[1])
        items.append(event(
            slug, name, guess_category(name), "Melikgazi (mekan için kaynağa bakın)",
            date, clock, url, organizer="Melikgazi Belediyesi",
        ))
    require(items, "Melikgazi Belediyesi")
    return items


PARSERS = {
    "erciyes-universitesi": erciyes,
    "eru-yapay-zeka": eru_yapay_zeka,
    "kayseri-buyuksehir": kayseri_buyuksehir,
    "melikgazi-belediyesi": melikgazi,
}
