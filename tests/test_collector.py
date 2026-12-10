"""Ağ erişimi olmayan testler. Buradaki etkinlikler yalnızca test verisidir.

Çalıştırma:  python -m unittest discover -s tests -v
"""

import unittest

from collector import collect as C
from collector import sources as S
from collector.common import SourceError, guess_category, is_cancelled, parse_tr_date

TODAY = "2030-01-10"
CONFIG = {"sources": [
    {"key": "a", "name": "A", "url": "https://a.example", "enabled": True},
    {"key": "b", "name": "B", "url": "https://b.example", "enabled": True},
    {"key": "kapali", "name": "C", "url": "https://c.example", "enabled": False},
]}


def ev(number, name, date, time="18:00"):
    return S.event(number, name, "Kültür", "Test Salonu", date, time, "https://a.example/" + str(number))


def run(a, b, previous=None):
    def parser(result):
        def inner(fetcher, today):
            if isinstance(result, Exception):
                raise result
            return result
        return inner

    return C.collect(CONFIG, previous or {}, {"a": parser(a), "b": parser(b)},
                     today=TODAY, fetcher=object(), now="2030-01-10T06:00:00+03:00")


class CollectTests(unittest.TestCase):
    def test_past_events_are_dropped(self):
        feed = run([ev(1, "Eski", "2030-01-09"), ev(2, "Bugun", TODAY), S.past_stub(3, "2029-01-01")], [])
        self.assertEqual([e["name"] for e in feed["events"]], ["Bugun"])
        self.assertEqual(feed["sources"][0]["found"], 3)

    def test_duplicates_by_id_and_by_content(self):
        feed = run([ev(1, "Konser", "2030-02-01"), ev(1, "Konser tekrar", "2030-02-01")],
                   [ev(9, "KONSER!", "2030-02-01")])
        self.assertEqual(len(feed["events"]), 1)
        self.assertEqual(feed["events"][0]["source_key"], "a")

    def test_same_name_different_time_is_kept(self):
        feed = run([ev(1, "Oyun", "2030-02-01", "14:00"), ev(2, "Oyun", "2030-02-01", "20:00")], [])
        self.assertEqual(len(feed["events"]), 2)

    def test_failed_source_keeps_previous_events(self):
        first = run([ev(1, "A etkinligi", "2030-02-01")], [ev(2, "B etkinligi", "2030-02-02")])
        second = run(SourceError("HTTP 503"), [ev(2, "B etkinligi", "2030-02-02")], first)
        self.assertEqual(sorted(e["name"] for e in second["events"]), ["A etkinligi", "B etkinligi"])
        self.assertFalse(second["sources"][0]["ok"])
        self.assertIn("HTTP 503", second["sources"][0]["error"])
        self.assertEqual(second["sources"][0]["last_success"], first["generated_at"])
        self.assertTrue(second["sources"][1]["ok"])

    def test_failed_source_does_not_keep_past_events(self):
        previous = {"events": [dict(ev(1, "Gecmis", "2030-01-01"), source_key="a")]}
        feed = run(ValueError("bozuk"), [], previous)
        self.assertEqual(feed["events"], [])

    def test_disabled_source_is_not_run(self):
        self.assertEqual([s["key"] for s in run([], [])["sources"]], ["a", "b"])

    def test_cancelled_event_is_reported_not_removed(self):
        feed = run([ev(1, "Konser (İPTAL)", "2030-02-01")], [])
        self.assertEqual(feed["events"][0]["status"], "cancelled")

    def test_only_verified_future_showtimes(self):
        good = {"movie_title": "Test", "date": "2030-01-11", "time": "19:00", "source_url": "https://x.example"}
        data = {"cinemas": [{"external_id": "s", "name": "Salon", "showtimes": [
            good,
            dict(good, source_url=""),
            dict(good, date="2030-01-01"),
            dict(good, time="25:00"),
            dict(good, movie_title=""),
        ]}]}
        self.assertEqual(C.cinema_section(data, TODAY)[0]["showtimes"], [good])


class ParserTests(unittest.TestCase):
    def test_turkish_dates(self):
        self.assertEqual(parse_tr_date("17 Aralık 2026 Perşembe 09:30"), ("2026-12-17", "09:30"))
        self.assertEqual(parse_tr_date("3 ŞUBAT 2030"), ("2030-02-03", None))
        self.assertEqual(parse_tr_date("31 Şubat 2030"), (None, None))
        self.assertEqual(parse_tr_date("tarih yok"), (None, None))

    def test_cancel_and_category(self):
        self.assertTrue(is_cancelled("Etkinlik Ertelendi"))
        self.assertFalse(is_cancelled("Bahar Konseri"))
        self.assertEqual(guess_category("Kış Spor Turnuvası"), "Spor")

    def test_missing_values_are_not_invented(self):
        item = ev(1, "Ad", "2030-02-01", None)
        for key in ("event_time", "price", "latitude", "longitude"):
            self.assertNotIn(key, item)

    def test_changed_page_structure_is_an_error(self):
        class Empty:
            def get(self, url):
                return "<html><body>yeni tasarim</body></html>"

        for key, parser in S.PARSERS.items():
            with self.subTest(key), self.assertRaises(SourceError):
                parser(Empty(), TODAY)

    def test_json_ld_event(self):
        class Pages:
            def get(self, url):
                if url.endswith("/etkinlikler"):
                    return '<a href="/etkinlik-detay?slug=deneme">x</a>'
                return ('<script type="application/ld+json">{"@type":"Event","name":"Test Atolyesi",'
                        '"startDate":"2030-03-01T14:00:00+03:00","eventStatus":"https://schema.org/EventCancelled"}</script>')

        item = S.eru_yapay_zeka(Pages(), TODAY)[0]
        self.assertEqual((item["event_date"], item["event_time"], item["status"]),
                         ("2030-03-01", "14:00", "cancelled"))


if __name__ == "__main__":
    unittest.main()
