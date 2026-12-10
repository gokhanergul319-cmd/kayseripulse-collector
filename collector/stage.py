"""Konser ve tiyatro kaynakları.

- Erciyes Kültür Merkezi: resmi mekan sitesi (WordPress API + etkinlik sayfası).
- JJ Pub Kayseri: resmi mekan sitesi (schema.org etkinlik verisi).
- Kayseri Devlet Tiyatrosu: temsil takvimi kulturemeksen.org.tr sayfalarından; oraya
  ulaşılamazsa devtiyatro.gov.tr. Oyun listesi ve afiş için tiyatroya.com.
Kaynakta olmayan bilgi (fiyat, saat) boş bırakılır.
"""

import datetime
import json
import re
import urllib.parse

from .common import SourceError, clean, is_cancelled, tr_lower
from .sources import event, json_ld, past_stub, require

EKM = "https://erciyeskulturmerkezi.com"
EKM_ADDRESS = "Erciyes Kültür Merkezi, Köşk Mah. Talas Blv. No:65 Melikgazi"
EKM_POINT = {"latitude": 38.698991, "longitude": 35.529523}
EKM_TYPES = {"konser": "Konserler", "tiyatro": "Kültür", "muzikal": "Kültür"}

JJ = "https://jjpubkayseri.jollyjoker.com.tr"

DT_ADDRESS = "Sahabiye Mah. İstasyon Cad. No:22/A Kocasinan"
DT_POINT = {"latitude": 38.725786, "longitude": 35.485958}
EMEKSEN = "https://kulturemeksen.org.tr/tr/sahne"
DEVTIYATRO = "https://devtiyatro.gov.tr/oyunlar/"
TIYATROYA = "https://tiyatroya.com"


def nodes(page):
    """Sayfadaki tüm schema.org nesneleri (@graph içindekiler dahil)."""
    for block in json_ld(page):
        for item in block if isinstance(block, list) else [block]:
            if isinstance(item, dict):
                yield from (n for n in item.get("@graph", [item]) if isinstance(n, dict))


def is_event(node):
    return str(node.get("@type", "")).endswith("Event") and node.get("startDate")


def https(url):
    return url if isinstance(url, str) and url.startswith("https://") and len(url) <= 500 else None


# ---------- Erciyes Kültür Merkezi ----------

def ekm_start(page):
    """(tarih, saat). datetime özniteliği 3 saat ileri yazıldığı için görünen saatle karşılaştırılır."""
    stamp = re.search(r'etkinlik_baslangici[^>]*datetime="(\d{4}-\d\d-\d\dT\d\d:\d\d)', page)
    if not stamp:
        return None, None
    shown = re.search(r"Başlangıç Saati:\s*(\d{1,2}):(\d\d)", clean(page))
    clock = f"{int(shown[1]):02d}:{shown[2]}" if shown else None
    moment = datetime.datetime.fromisoformat(stamp[1])
    shifted = moment - datetime.timedelta(hours=3)
    if clock and shifted.strftime("%H:%M") == clock:
        moment = shifted
    return moment.date().isoformat(), clock


def ekm(fetcher, today):
    listing = fetcher.get(EKM + "/wp-json/wp/v2/etkinlik?per_page=60&_embed=wp:featuredmedia,wp:term")
    try:
        posts = json.loads(listing)
    except ValueError:
        raise SourceError("EKM listesi okunamadı")
    require(posts, "Erciyes Kültür Merkezi")
    oldest = (datetime.date.fromisoformat(today) - datetime.timedelta(days=300)).isoformat()
    items = []

    for post in posts:
        embedded = post.get("_embedded", {})
        slugs = [t.get("slug") for group in embedded.get("wp:term", []) for t in group]
        # Konser etiketi öncelikli; stand-up, söyleşi vb. kapsam dışı.
        kind = next((k for k in EKM_TYPES if k in slugs), None)
        if not kind or post.get("date", "") < oldest:
            continue
        url = post["link"]
        page = fetcher.get(url)
        date, clock = ekm_start(page)
        if not date:
            continue
        if date < today:
            items.append(past_stub(post["id"], date))
            continue
        hall = re.search(r'(?s)Salon:\s*<br>\s*<span class="salon-style">(.*?)</span>', page)
        ticket = re.search(r'class="[^"]*biletButton" href="([^"]+)"', page)
        media = embedded.get("wp:featuredmedia") or [{}]
        hall = clean(hall[1]) if hall else ""
        items.append(event(
            post["id"], clean(post["title"]["rendered"]), EKM_TYPES[kind],
            f"{hall}, {EKM_ADDRESS}" if hall else EKM_ADDRESS, date, clock, url,
            description=clean(post.get("content", {}).get("rendered"), 1200),
            image=https(media[0].get("source_url")),
            ticket_url=https(ticket[1]) if ticket else None,
            organizer="Erciyes Kültür Merkezi", **EKM_POINT))

    require(items, "Erciyes Kültür Merkezi")
    return items


# ---------- JJ Pub Kayseri ----------

def jj_pub(fetcher, today):
    listing = fetcher.get(JJ + "/etkinlikler")
    links = sorted(set(re.findall(r'href="(?:' + re.escape(JJ) + r')?(/etkinlik/(\w+)/[\w-]+/(\d{4}-\d\d-\d\d))"', listing)),
                   key=lambda m: m[2])
    require(links, "JJ Pub Kayseri")
    items = []

    for path, code, listed in links[:40]:
        if listed < today:
            items.append(past_stub(code, listed))
            continue
        url = JJ + path
        node = next((n for n in nodes(fetcher.get(url)) if is_event(n)), None)
        # DJ geceleri konser sayılmaz.
        if not node or tr_lower(node.get("name", "")).startswith("dj "):
            continue
        location = node.get("location") or {}
        address = location.get("address") or {}
        geo = location.get("geo") or {}
        offers = node.get("offers") or []
        offers = offers if isinstance(offers, list) else [offers]
        prices = [o["price"] for o in offers if isinstance(o.get("price"), (int, float)) and o["price"] > 0]
        images = node.get("image") or []
        item = event(
            code, clean(node["name"]), "Konserler",
            ", ".join(filter(None, [location.get("name"), address.get("streetAddress"), address.get("addressLocality")])),
            node["startDate"][:10], node["startDate"][11:16], url,
            # Her sayfada yinelenen tanıtım cümlesi atılır.
            description=re.sub(r"\s*Bilet fiyatları, kapı açılış saati[^.]*\.", "", clean(node.get("description"), 600)),
            image=https(images[0] if isinstance(images, list) and images else images),
            ticket_url=url, price=min(prices) if prices else None, organizer="Jolly Joker",
            latitude=geo.get("latitude"), longitude=geo.get("longitude"))
        if re.search("Cancelled|Postponed", str(node.get("eventStatus"))):
            item["status"] = "cancelled"
        items.append(item)

    require(items, "JJ Pub Kayseri")
    return items


# ---------- Kayseri Devlet Tiyatrosu ----------

def base_slug(slug):
    return re.sub(r"-\d+$", "", slug)


def play_slugs(fetcher, today):
    """({oyun adı kısaltması: tiyatroya kısaltması veya None}, hatalar)."""
    plays, errors = {}, []
    start = datetime.date.fromisoformat(today).replace(day=1)
    for _ in range(3):
        url = f"{EMEKSEN}/kurum/devlet-tiyatrolari?sehir=Kayseri&ay={start:%Y-%m}"
        try:
            for slug in re.findall(r'href="/tr/sahne/eser/dt-([a-z0-9-]+)', fetcher.get(url)):
                plays.setdefault(slug, None)
        except SourceError as error:
            errors.append(str(error))
        start = (start + datetime.timedelta(days=32)).replace(day=1)
    try:
        for slug in re.findall(r'href="/oyun/([a-z0-9-]+)"', fetcher.get(TIYATROYA + "/sehir/kayseri")):
            match = next((p for p in plays if p in (slug, base_slug(slug))), base_slug(slug))
            plays[match] = slug
    except SourceError as error:
        errors.append(str(error))
    return plays, errors


def performances(fetcher, slug):
    """Oyun sayfasındaki Kayseri temsilleri. (nesneler, kaynak adresi, liste eksiksiz mi)"""
    url = f"{EMEKSEN}/eser/dt-{slug}"
    try:
        found, complete = list(nodes(fetcher.get(url))), True
    except SourceError:
        url = DEVTIYATRO + slug
        found, complete = list(nodes(fetcher.get(url))), False
    local = [n for n in found if is_event(n)
             and "kayseri" in tr_lower(json.dumps(n.get("location"), ensure_ascii=False))]
    return local, url, complete


def poster(fetcher, slug):
    try:
        page = fetcher.get(f"{TIYATROYA}/oyun/{slug}")
    except SourceError:
        return None
    match = re.search(r'<meta property="og:image" content="(https://tiyatroya\.com/catalogue-media/[^"]+)"', page)
    return match[1] if match else None


def devlet_tiyatrosu(fetcher, today):
    plays, errors = play_slugs(fetcher, today)
    if not plays:
        raise SourceError("Oyun listesi alınamadı: " + "; ".join(errors)[:200])
    items = []

    for slug, other in sorted(plays.items()):
        try:
            found, url, complete = performances(fetcher, slug)
        except SourceError as error:
            errors.append(str(error))
            continue
        image = poster(fetcher, other or slug) if found else None
        for node in found:
            date, clock = node["startDate"][:10], node["startDate"][11:16]
            if date < today:
                continue
            offers = node.get("offers") or {}
            offers = offers[0] if isinstance(offers, list) and offers else offers
            ticket = offers.get("url") if isinstance(offers, dict) else None
            if ticket:
                ticket = urllib.parse.urlunsplit(urllib.parse.urlsplit(ticket)[:3] + ("", ""))
            hall = clean((node.get("location") or {}).get("name"))
            if hall.isupper():
                hall = "Kayseri Devlet Tiyatrosu Sahnesi"
            name = clean(node["name"])
            item = event(
                f"{slug}|{date}|{clock}", name, "Kültür", f"{hall}, {DT_ADDRESS}", date, clock, url,
                description=clean(node.get("description"), 1200), image=image, ticket_url=https(ticket),
                price=offers.get("price") if isinstance(offers, dict) else None,
                organizer="Kayseri Devlet Tiyatrosu", **DT_POINT)
            if is_cancelled(name) or re.search("Cancelled|Postponed", str(node.get("eventStatus"))):
                item["status"] = "cancelled"
            if complete:
                # Bu oyunun tüm temsilleri görüldü: listeden düşen temsil iptal sayılabilir.
                item["series"] = slug
            items.append(item)

    if not items:
        raise SourceError("Kayseri temsili bulunamadı: " + "; ".join(errors)[:200])
    return items


PARSERS = {"ekm": ekm, "jjpub-kayseri": jj_pub, "devlet-tiyatrosu": devlet_tiyatrosu}
