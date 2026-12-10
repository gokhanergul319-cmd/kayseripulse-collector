"""Kütüphaneler.

- Konum: Kayseri Büyükşehir Belediyesi açık veri seti (CC BY 4.0).
- Saat, adres, telefon, üyelik: kutuphane.kayseri.bel.tr
(kayseri.kutuphane.gov.tr robots.txt ile otomatik erişimi yasakladığı için kullanılmaz.)
Resmi sayfada olmayan bilgi boş bırakılır; sitede "bilgi mevcut değil" yazar.
"""

import json
import re
import urllib.parse

from .common import SourceError, clean, tr_lower

DATASET_PAGE = "https://acikveri.kayseri.bel.tr/veri-seti/kayseri-kutuphaneler/31"
KBB = "https://kutuphane.kayseri.bel.tr/Kutuphaneler/"
DAYS = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
MEMBERSHIP = ("Üyelik kütüphane danışmasında şahsen, T.C. kimlik kartıyla yapılır. İlk üyelik ve kart 3 TL, "
              "kart yenileme 20 TL. 15 gün süreyle 1 kitap ödünç verilir.")
MEMBERSHIP_EN = ("Register in person at the library desk with a Turkish ID card. First membership and card: 3 TL, "
                 "card replacement: 20 TL. One book can be borrowed for 15 days.")


def name_key(name):
    return re.sub(r"[\W_]+", "", tr_lower(name or ""))


def dataset(fetcher):
    """{ad anahtarı: (enlem, boylam)}"""
    page = fetcher.get(DATASET_PAGE)
    path = re.search(r'href="(/uploads/data/[^"]+\.geojson)"', page)
    if not path:
        raise SourceError("Açık veri sayfasında GeoJSON bağlantısı bulunamadı")
    text = fetcher.get(urllib.parse.urljoin(DATASET_PAGE, path[1])).lstrip("﻿")
    try:
        features = json.loads(text)["features"]
        result = {}
        for feature in features:
            lon, lat = feature["geometry"]["coordinates"][:2]
            if 37 < lat < 40 and 34 < lon < 37:
                result[name_key(feature["properties"].get("ADI"))] = (round(lat, 6), round(lon, 6))
    except (ValueError, KeyError, TypeError):
        raise SourceError("Açık veri GeoJSON biçimi değişmiş")
    if not result:
        raise SourceError("Açık veri setinde kütüphane yok")
    return result


def parse_hours(text):
    """7 öğeli liste (Pazartesi ilk): ['09:00','21:00'] veya None (kapalı). Eksikse tümü None döner."""
    start = text.find("Saatler")
    section = text[start:start + 600] if start >= 0 else ""
    hours = []
    for day in DAYS:
        match = re.search(day + r"\s+(KAPALI|([01]\d|2[0-3]):([0-5]\d)\s*/\s*([01]\d|2[0-4]):([0-5]\d))", section)
        if not match:
            return None
        hours.append(None if match[1] == "KAPALI" else [f"{match[2]}:{match[3]}", f"{match[4]}:{match[5]}"])
    return hours


def kbb_details(fetcher, slug):
    text = clean(fetcher.get(KBB + slug))
    contact = re.search(r"İletişim Adres (.{5,200}?) Telefon ([\d ()+]{7,20}?) E-mail", text)
    hours = parse_hours(text)
    if not contact or hours is None:
        raise SourceError(f"Kütüphane sayfası okunamadı: {slug}")
    details = {"place": contact[1].strip(), "phone": contact[2].strip(), "hours": hours, "source_url": KBB + slug}
    if "Resmi Tatillerde" in text:
        details["closed_on_holidays"] = True
    if "Üyelik için" in text:
        details.update(membership=MEMBERSHIP, membership_en=MEMBERSHIP_EN)
    if "Çalışma masalarının" in text or "çalışma alanına" in text:
        details["study_area"] = True
    return details


def build(config, previous, fetcher, today, now):
    """(kütüphaneler, kaynak raporu). Okunamayan kütüphanenin önceki bilgisi korunur."""
    old = {x.get("external_id"): x for x in previous.get("libraries", [])}
    old_source = next((s for s in previous.get("sources", []) if s.get("key") == "kutuphaneler"), {})
    errors, result = [], []

    try:
        points = dataset(fetcher)
    except Exception as error:
        points = {}
        errors.append(f"açık veri: {error}")

    for entry in config.get("libraries", []):
        external_id = "library-" + entry["id"]
        before = old.get(external_id)
        item = {
            "external_id": external_id,
            "name": entry["name"],
            "name_en": entry["name_en"],
            "place": "Kayseri (adres bilgisi mevcut değil)",
            "source_url": DATASET_PAGE,
            "hours": None,
            "checked_at": today,
        }
        key = name_key(entry.get("dataset"))
        if key and key in points:
            item.update(latitude=points[key][0], longitude=points[key][1], coord_precision="exact", open_data=True)
        elif key and before and before.get("open_data"):
            item.update({k: before[k] for k in ("latitude", "longitude", "coord_precision", "open_data") if k in before})
        elif "latitude" in entry:
            item.update(latitude=entry["latitude"], longitude=entry["longitude"], coord_precision=entry["coord_precision"])
        elif key and points:
            errors.append(f"{entry['id']}: açık veri setinde artık yok")

        try:
            if entry["type"] == "kbb":
                item.update(kbb_details(fetcher, entry["page"]))
        except Exception as error:
            errors.append(f"{entry['id']}: {error}")
            if before:
                item = before
        result.append(item)

    report = {
        "key": "kutuphaneler", "name": "Kütüphaneler (açık veri + resmi sayfalar)", "url": DATASET_PAGE,
        "ok": not errors, "found": len(result), "upcoming": sum(1 for x in result if x.get("hours")),
        "error": "; ".join(errors)[:300] or None,
        "last_success": now if not errors else old_source.get("last_success"),
    }
    return result, report
