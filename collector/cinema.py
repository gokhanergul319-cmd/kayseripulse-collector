"""Sinema seansları ve vizyondaki filmler.

Sağlayıcılar (fetcher, venues, today) alır ve (seanslar, filmler) döndürür:
    seanslar: {salon external_id: [seans, ...]}   — salon listede varsa kaynak o salonu kapsar
    filmler:  [film, ...]
Kaynakta olmayan bilgi (fiyat, saat, açıklama) üretilmez.
"""

import json
import re

from .common import SourceError, clean, tr_lower

SIBEROFIS = "https://sinema.siberofis.com"
CINEFORA = "https://cinefora.com.tr"
DATE = r"20\d\d-\d\d-\d\d"
TIME = r"([01]\d|2[0-3]):[0-5]\d"


def movie_key(title):
    return re.sub(r"[\W_]+", "", tr_lower(title or ""))


def get_json(fetcher, url, **kwargs):
    try:
        return json.loads(fetcher.get(url, **kwargs))
    except ValueError:
        raise SourceError(f"Geçerli JSON dönmedi: {url}")


def compact(item):
    return {key: value for key, value in item.items() if value not in (None, "")}


def https(url):
    return url if isinstance(url, str) and url.startswith("https://") and len(url) <= 500 else None


# ---------- sinema.siberofis.com (açık API, anahtarsız) ----------

def siberofis_all(fetcher, kind):
    rows, offset = [], 0
    while offset < 5000:
        data = get_json(fetcher, f"{SIBEROFIS}/api/search?type={kind}&city=Kayseri&limit=1000&offset={offset}")
        rows += data.get("results", [])
        if not data.get("truncated"):
            break
        offset += 1000
    return rows


def siberofis(fetcher, venues, today):
    wanted = {v["feed"]["theater"]: v["external_id"] for v in venues}
    sessions = siberofis_all(fetcher, "sessions")
    if not sessions:
        raise SourceError("Kayseri için seans dönmedi")
    showtimes = {external_id: [] for external_id in wanted.values()}

    for row in sessions:
        theater = (row.get("theater") or {}).get("name")
        session, movie = row.get("session") or {}, row.get("movie") or {}
        date, time = session.get("show_date", ""), session.get("show_time", "")
        if (theater not in wanted or not movie.get("title") or date < today
                or not re.fullmatch(DATE, date) or not re.fullmatch(TIME, time)):
            continue
        language = session.get("language")
        labels = [session.get("format"), language if language != "Bilinmiyor" else None]
        hall = session.get("hall_name")
        showtimes[wanted[theater]].append(compact({
            "movie_title": clean(movie["title"], 255),
            "date": date,
            "time": time,
            "hall": hall if hall != "Sinema Salonu" else None,  # genel etiket, bilgi taşımıyor
            "format": " · ".join(x for x in labels if x),
            "ticket_url": https(session.get("booking_url")),
            "source_url": SIBEROFIS + "/sehir/kayseri",
        }))

    if not any(showtimes.values()):
        raise SourceError("Beklenen salonlar yanıtta yok; salon adları değişmiş olabilir")

    movies = []
    for movie in siberofis_all(fetcher, "movies"):
        local = movie.get("poster_local")
        movies.append(compact({
            "title": clean(movie.get("title"), 255),
            "original_title": clean(movie.get("original_title"), 255),
            "genres": clean(movie.get("genres"), 255),
            "duration_min": movie.get("duration_min"),
            "age_rating": clean(movie.get("age_rating"), 50),
            "overview": clean(movie.get("overview"), 1500),
            "release_date": movie.get("release_date"),
            "poster_url": SIBEROFIS + local if str(local).startswith("/poster/") else https(movie.get("poster_url")),
            "source_url": SIBEROFIS + "/sehir/kayseri",
        }))
    return showtimes, movies


# ---------- Cinefora (salonun kendi sitesi) ----------
# Kullanım koşulları metin ve görsellerin kopyalanmasını yasaklıyor; yalnızca
# olgusal bilgi alınır (film adı, tür, süre, saat, salon, fiyat). Afiş ve özet alınmaz.

def listing(data):
    result = data.get("data") if isinstance(data, dict) else data
    if not isinstance(result, list):
        raise SourceError("Cinefora yanıt biçimi değişmiş")
    return result


def cinefora_prices(pages, slug_part):
    """{('2D', 'Tam'): 160, ...}. Bulunamazsa boş."""
    for page in pages:
        slug = str(page.get("slug", ""))
        if slug_part in slug and "fiyat" in slug:
            text = clean(str(page.get("content", "")))
            return {(f, k): int(p) for f, k, p in re.findall(r"(2D|3D) Sinema (Öğrenci|Tam) (\d{2,4}) ?TL", text)}
    return {}


def cinefora(fetcher, venues, today):
    api = CINEFORA + "/api/"
    branches = {b.get("slug"): b.get("_id") for b in listing(get_json(fetcher, api + "branches"))}
    films = {m.get("_id"): m for m in listing(get_json(fetcher, api + "movies"))}
    pages = listing(get_json(fetcher, api + "pages"))
    showtimes, used = {}, {}

    for venue in venues:
        slug = venue["feed"]["branch"]
        if slug not in branches:
            raise SourceError(f"Şube bulunamadı: {slug}")
        prices = cinefora_prices(pages, venue["feed"].get("price_page", slug))
        # Uç nokta tüm geçmişi döndürdüğü için sınır yüksek tutulur.
        rows = listing(get_json(fetcher, f"{api}showtimes?branch_id={branches[slug]}", limit=20_000_000))
        if not rows:
            raise SourceError("Seans listesi boş döndü")
        result = showtimes[venue["external_id"]] = []

        for row in rows:
            film = films.get(row.get("movie_id"))
            date, time = str(row.get("show_date", "")), str(row.get("show_time", ""))
            if (not film or not row.get("is_active") or row.get("branch_id") != branches[slug]
                    or date < today or not re.fullmatch(DATE, date) or not re.fullmatch(TIME, time)):
                continue
            screen = row.get("format") or ""
            student = prices.get((screen, "Öğrenci"))
            labels = [screen, row.get("language"), f"Öğrenci {student} TL" if student else None]
            title = clean(film.get("title"), 255)
            used[row["movie_id"]] = film
            result.append(compact({
                "movie_title": title,
                "date": date,
                "time": time,
                "hall": row.get("hall_number"),
                "format": " · ".join(x for x in labels if x),
                "price": prices.get((screen, "Tam")),
                "source_url": f"{CINEFORA}/salonlarimiz/{slug}",
            }))

    movies = [compact({
        "title": clean(f.get("title"), 255),
        "original_title": clean(f.get("original_title"), 255),
        "genres": ", ".join(f.get("genres") or [])[:255],
        "duration_min": f.get("duration"),
        "source_url": f"{CINEFORA}/film/{f.get('slug', '')}",
    }) for f in used.values()]
    return showtimes, movies


PROVIDERS = {
    "siberofis": ("sinema.siberofis.com (Paribu Cineverse)", SIBEROFIS, siberofis),
    "cinefora": ("Cinefora İldem Park", CINEFORA, cinefora),
}


def build(cinemas, enabled, previous, fetcher, today, now, providers=PROVIDERS):
    """Salon listesine otomatik seansları ekler. (salonlar, filmler, kaynak raporu) döndürür."""
    old_cinemas = {c.get("external_id"): c for c in previous.get("cinemas", [])}
    old_sources = {s.get("key"): s for s in previous.get("sources", [])}
    old_movies = {movie_key(m.get("title")): m for m in previous.get("movies", [])}
    result = {c["external_id"]: dict(c) for c in cinemas}
    movies, report = [], []

    for key in enabled:
        name, url, provider = providers[key]
        venues = [c for c in cinemas if c.get("feed", {}).get("provider") == key]
        if not venues:
            continue
        entry = {"key": "sinema-" + key, "name": name, "url": url, "ok": True, "found": 0,
                 "upcoming": 0, "error": None, "last_success": now}
        try:
            showtimes, found = provider(fetcher, venues, today)
            movies += found
            entry["found"] = len(found)
        except Exception as error:
            # Hata: önceki çalışmanın geçmemiş seansları korunur.
            showtimes = {
                v["external_id"]: [s for s in old_cinemas.get(v["external_id"], {}).get("showtimes", [])
                                   if s.get("date", "") >= today]
                for v in venues
            }
            titles = {movie_key(s["movie_title"]) for rows in showtimes.values() for s in rows}
            movies += [old_movies[t] for t in titles if t in old_movies]
            entry.update(ok=False, error=f"{type(error).__name__}: {error}"[:300],
                         last_success=old_sources.get(entry["key"], {}).get("last_success"))

        for external_id, rows in showtimes.items():
            # auto: site bu salonun otomatik seanslarını bu listeyle değiştirir.
            result[external_id].update(
                showtimes=sorted(rows, key=lambda s: (s["date"], s["time"], s["movie_title"])), auto=True)
            entry["upcoming"] += len(rows)
        report.append(entry)

    venues = [{k: v for k, v in c.items() if k != "feed"} for c in result.values()]
    return venues, merge_movies(movies, venues), report


def merge_movies(movies, cinemas):
    """Aynı filmi tek kayıtta toplar, seans adlarını eşitler, seansı olmayan filmi çıkarır."""
    index, merged = {}, []
    for movie in movies:
        if not movie.get("title"):
            continue
        keys = [k for k in (movie_key(movie["title"]), movie_key(movie.get("original_title"))) if k]
        target = next((index[k] for k in keys if k in index), None)
        if target is None:
            target = dict(movie)
            merged.append(target)
        else:  # ilk kaynak önceliklidir; yalnızca eksik alanlar tamamlanır
            for field, value in movie.items():
                target.setdefault(field, value)
        for k in keys:
            index.setdefault(k, target)

    showing = set()
    for cinema in cinemas:
        for show in cinema.get("showtimes", []):
            movie = index.get(movie_key(show["movie_title"]))
            if movie:
                show["movie_title"] = movie["title"]
            showing.add(movie_key(show["movie_title"]))

    return sorted((m for m in merged if movie_key(m["title"]) in showing), key=lambda m: m["title"])
