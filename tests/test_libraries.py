import json
import unittest

from collector import libraries

PAGE = (
    "<h4>İletişim</h4><p>Adres</p><p>Örnek Mah. Deneme Cad. No:1 Melikgazi</p><p>Telefon</p><p>0352 000 00 00</p>"
    "<p>E-mail a@b.tr</p><p>Üyelik için başvurun. Çalışma masalarının kullanımı serbesttir.</p>"
    "<h4>Saatler</h4><ul><li>Pazartesi 09:00 / 21:00</li><li>Salı 09:00 / 21:00</li><li>Çarşamba 09:00 / 21:00</li>"
    "<li>Perşembe 09:00 / 21:00</li><li>Cuma 09:00 / 21:00</li><li>Cumartesi 09:00 / 18:00</li><li>Pazar KAPALI</li></ul>"
    "<p>Resmi Tatillerde Kütüphanelerimiz Hizmete Kapalıdır.</p>"
)
GEOJSON = json.dumps({"features": [{"properties": {"ADI": "DENEME KÜTÜPHANESİ"},
                                    "geometry": {"coordinates": [35.5, 38.7]}}]})
CONFIG = {"libraries": [
    {"id": "a", "name": "Deneme", "name_en": "Test", "type": "kbb", "page": "a", "dataset": "Deneme Kütüphanesi"},
    {"id": "b", "name": "Saatsiz", "name_en": "No hours", "type": "dataset", "dataset": "Olmayan"},
]}


class Fake:
    def __init__(self, broken=False):
        self.broken = broken

    def get(self, url, limit=None):
        if url == libraries.DATASET_PAGE:
            return '<a href="/uploads/data/x/kutuphaneler-1.geojson">GeoJSON</a>'
        if url.endswith(".geojson"):
            return GEOJSON
        if self.broken:
            raise OSError("erişilemedi")
        return PAGE


class LibraryTests(unittest.TestCase):
    def build(self, fetcher, previous=None):
        return libraries.build(CONFIG, previous or {}, fetcher, "2026-12-10", "2026-12-10T10:00:00+03:00")

    def test_official_page_and_open_data(self):
        first, second = self.build(Fake())[0]
        self.assertEqual(first["hours"][0], ["09:00", "21:00"])
        self.assertEqual(first["hours"][5], ["09:00", "18:00"])
        self.assertIsNone(first["hours"][6])
        self.assertEqual(first["phone"], "0352 000 00 00")
        self.assertEqual((first["latitude"], first["longitude"]), (38.7, 35.5))
        self.assertTrue(first["closed_on_holidays"] and first["study_area"] and first["open_data"])
        self.assertNotIn("wifi", first)

    def test_unknown_is_not_invented(self):
        second = self.build(Fake())[0][1]
        self.assertIsNone(second["hours"])
        self.assertNotIn("latitude", second)
        self.assertNotIn("phone", second)

    def test_incomplete_hours_rejected(self):
        self.assertIsNone(libraries.parse_hours("Saatler Pazartesi 09:00 / 21:00 Salı KAPALI"))

    def test_failure_keeps_previous_data(self):
        good = self.build(Fake())[0]
        again, report = self.build(Fake(broken=True), {"libraries": good})
        self.assertEqual(again[0], good[0])
        self.assertFalse(report["ok"])


if __name__ == "__main__":
    unittest.main()
