import json
import unittest
import urllib.robotparser

from collector import collect, common, stage


def page(*nodes):
    return '<script type="application/ld+json">%s</script>' % json.dumps({"@graph": list(nodes)})


def show(start, city="Kayseri", status="https://schema.org/EventScheduled"):
    return {"@type": "TheaterEvent", "name": "Deneme Oyunu", "startDate": start, "eventStatus": status,
            "location": {"name": f"{city} Sahnesi"}, "offers": {"url": "https://bilet.example/x?utm=1"}}


class Fake:
    def __init__(self, pages):
        self.pages = pages

    def get(self, url, limit=None):
        for part, body in self.pages.items():
            if part in url:
                return body
        raise common.SourceError("yok: " + url)


class StageTests(unittest.TestCase):
    def test_ekm_time_offset(self):
        html = '<time class="x etkinlik_baslangici" datetime="2027-01-22T23:00:00+03:00">x</time> Başlangıç Saati: 20:00'
        self.assertEqual(stage.ekm_start(html), ("2027-01-22", "20:00"))
        html = '<time class="x etkinlik_baslangici" datetime="2027-01-23T00:00:00+03:00">x</time> Başlangıç Saati: 21:00'
        self.assertEqual(stage.ekm_start(html), ("2027-01-22", "21:00"))

    def test_theatre_only_kayseri_future(self):
        fetcher = Fake({
            "sehir=Kayseri&ay": '<a href="/tr/sahne/eser/dt-deneme">x</a>',
            "eser/dt-deneme": page(show("2026-12-15T20:00:00+03:00"), show("2026-12-16T20:00:00+03:00", "Konya"),
                                   show("2026-12-01T20:00:00+03:00")),
        })
        items = stage.devlet_tiyatrosu(fetcher, "2026-12-10")
        self.assertEqual([(i["event_date"], i["event_time"]) for i in items], [("2026-12-15", "20:00")])
        self.assertEqual(items[0]["ticket_url"], "https://bilet.example/x")
        self.assertNotIn("price", items[0])

    def test_removed_performance_is_cancelled(self):
        old = [{"external_id": "a|2026-12-20|20:00", "series": "a", "event_date": "2026-12-20", "status": "scheduled"},
               {"external_id": "b|2026-12-20|20:00", "series": "b", "event_date": "2026-12-20", "status": "scheduled"}]
        new = [{"external_id": "a|2026-12-21|20:00", "series": "a", "event_date": "2026-12-21"}]
        result = collect.dropped(old, new, "2026-12-10")
        self.assertEqual([(i["external_id"], i["status"]) for i in result], [("a|2026-12-20|20:00", "cancelled")])

    def test_longest_robots_rule_wins(self):
        fetcher = common.Fetcher(delay=0)

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, limit):
                return b"User-agent: *\nAllow: /\nAllow: /api/feed\nDisallow: /api/\n"

        fetcher._open = lambda url: Response()
        rules = fetcher._rules("https://ornek.tr/")
        self.assertFalse(rules.can_fetch("EventCollectorBot/1.0", "https://ornek.tr/api/x.ics"))
        self.assertTrue(rules.can_fetch("EventCollectorBot/1.0", "https://ornek.tr/api/feed"))
        self.assertTrue(rules.can_fetch("EventCollectorBot/1.0", "https://ornek.tr/sayfa"))

    def test_concert_category(self):
        self.assertEqual(common.guess_category("Bahar Konseri"), "Konserler")
        self.assertEqual(common.guess_category("Konservatuvar sergisi"), "Kültür")


if __name__ == "__main__":
    unittest.main()
