"""Ortak yardımcılar: kibar HTTP istemcisi, robots.txt kontrolü, metin ve tarih ayrıştırma."""

import datetime
import html
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser

USER_AGENT = "EventCollectorBot/1.0"
TIMEOUT = 25
MAX_BYTES = 3_000_000
DELAY_SECONDS = 1.5

TR = datetime.timezone(datetime.timedelta(hours=3))

MONTHS = {
    "ocak": 1, "şubat": 2, "mart": 3, "nisan": 4, "mayıs": 5, "haziran": 6,
    "temmuz": 7, "ağustos": 8, "eylül": 9, "ekim": 10, "kasım": 11, "aralık": 12,
}


class SourceError(Exception):
    pass


class Fetcher:
    """Aynı siteye istekler arasında bekler ve robots.txt kurallarına uyar."""

    def __init__(self, delay=DELAY_SECONDS):
        self.delay = delay
        self.robots = {}
        self.last = {}

    def _open(self, url):
        host = urllib.parse.urlsplit(url).netloc
        wait = self.delay - (time.monotonic() - self.last.get(host, -self.delay))
        if wait > 0:
            time.sleep(wait)
        self.last[host] = time.monotonic()
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "tr"})
        return urllib.request.urlopen(request, timeout=TIMEOUT)

    def _rules(self, url):
        parts = urllib.parse.urlsplit(url)
        base = f"{parts.scheme}://{parts.netloc}"
        if base not in self.robots:
            parser = urllib.robotparser.RobotFileParser()
            try:
                with self._open(base + "/robots.txt") as response:
                    text = response.read(MAX_BYTES).decode("utf-8", "ignore")
                parser.parse([] if text.lstrip().startswith("<") else text.splitlines())
            except urllib.error.HTTPError as error:
                # 404/410: kural yok. Diğer hatalarda siteye dokunma.
                if error.code not in (404, 410):
                    raise SourceError(f"robots.txt okunamadı (HTTP {error.code})")
                parser.parse([])
            except OSError as error:
                raise SourceError(f"robots.txt okunamadı: {error}")
            # RFC 9309: en uzun eşleşen kural geçerlidir. Python ise ilk eşleşeni uygular;
            # "Allow: /" ardından gelen "Disallow: /api/" kuralını görmezden gelir.
            for group in [*parser.entries, parser.default_entry]:
                if group:
                    group.rulelines.sort(key=lambda rule: (-len(rule.path), not rule.allowance))
            self.robots[base] = parser
        return self.robots[base]

    def get(self, url, limit=MAX_BYTES):
        if not self._rules(url).can_fetch(USER_AGENT, url):
            raise SourceError(f"robots.txt izin vermiyor: {url}")
        try:
            with self._open(url) as response:
                return response.read(limit).decode("utf-8", "replace")
        except urllib.error.HTTPError as error:
            raise SourceError(f"HTTP {error.code}: {url}")
        except OSError as error:
            raise SourceError(f"Bağlantı hatası: {error}")


def clean(fragment, limit=None):
    """HTML parçasını düz metne çevirir."""
    text = re.sub(r"(?s)<(script|style)[^>]*>.*?</\1>", " ", fragment or "")
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit] if limit else text


def tr_lower(text):
    return text.replace("İ", "i").replace("I", "ı").lower()


def parse_tr_date(text):
    """'17 Aralık 2026 Perşembe 09:30' -> ('2026-12-17', '09:30'). Bulunamazsa (None, None)."""
    match = re.search(r"(\d{1,2})\s+([A-Za-zÇĞİÖŞÜçğıöşü]+)\s+(20\d\d)(?:\D{0,15}?(\d{1,2}):(\d\d))?", text or "")
    if not match:
        return None, None
    day, month_name, year, hour, minute = match.groups()
    month = MONTHS.get(tr_lower(month_name))
    if not month:
        return None, None
    try:
        date = datetime.date(int(year), month, int(day)).isoformat()
    except ValueError:
        return None, None
    clock = None
    if hour is not None and int(hour) < 24 and int(minute) < 60 and (int(hour), int(minute)) != (0, 0):
        clock = f"{int(hour):02d}:{minute}"
    return date, clock


def today():
    return datetime.datetime.now(TR).date().isoformat()


def guess_category(text, default="Kültür"):
    lowered = tr_lower(text)
    rules = [
        ("Gönüllülük", r"gönüllü|bağış|yardım kampanya|fidan dik"),
        ("Spor", r"\bspor|turnuva|maraton|koşu|futbol|voleybol|basketbol|yüzme|bisiklet|yamaç"),
        ("Konserler", r"konser(?!v)|dinleti"),
        ("Kültür", r"tiyatro|sergi|söyleşi|müzikal|gösteri|festival|sinema"),
    ]
    for category, pattern in rules:
        if re.search(pattern, lowered):
            return category
    return default


def is_cancelled(title):
    return bool(re.search(r"\biptal\b|iptal edil|ertelen", tr_lower(title)))
