"""Sinema toplama testleri (ağ yok; veriler yalnızca test içindir)."""

import json
import unittest

from collector import cinema
from collector.common import SourceError

TODAY = "2030-01-10"
VENUES = [{"external_id": "v1", "name": "Salon 1", "feed": {"provider": "p"}, "showtimes": []},
          {"external_id": "v2", "name": "Salon 2", "showtimes": []}]


def show(title, date=TODAY):
    return {"movie_title": title, "date": date, "time": "19:00", "source_url": "https://x.example"}


def build(provider, previous=None):
    return cinema.build(VENUES, ["p"], previous or {}, object(), TODAY, "simdi",
                        providers={"p": ("P", "https://x.example", provider)})


class CinemaTests(unittest.TestCase):
    def test_only_movies_with_showtimes_are_listed(self):
        venues, movies, report = build(lambda f, v, t: ({"v1": [show("Film A")]}, [{"title": "Film A"}, {"title": "Kalkan Film"}]))
        self.assertEqual([m["title"] for m in movies], ["Film A"])
        self.assertTrue(venues[0]["auto"])
        self.assertNotIn("auto", venues[1])
        self.assertNotIn("feed", venues[0])
        self.assertTrue(report[0]["ok"])

    def test_failure_keeps_future_showtimes_only(self):
        previous = {"cinemas": [{"external_id": "v1", "showtimes": [show("Film A"), show("Eski", "2030-01-01")]}],
                    "movies": [{"title": "Film A"}, {"title": "Eski"}]}

        def broken(f, v, t):
            raise SourceError("HTTP 503")

        venues, movies, report = build(broken, previous)
        self.assertEqual([s["movie_title"] for s in venues[0]["showtimes"]], ["Film A"])
        self.assertEqual([m["title"] for m in movies], ["Film A"])
        self.assertFalse(report[0]["ok"])

    def test_same_film_from_two_sources_is_merged(self):
        venues = [{"showtimes": [show("NİLS ve Uçan Kaz")]}]
        movies = cinema.merge_movies(
            [{"title": "Nils: Bulutların Ötesinde", "original_title": "X", "poster_url": "https://p"},
             {"title": "Nils ve Uçan Kaz", "original_title": "Nils Bulutların Ötesinde", "genres": "Animasyon"}], venues)
        self.assertEqual(len(movies), 1)
        self.assertEqual(venues[0]["showtimes"][0]["movie_title"], "Nils: Bulutların Ötesinde")
        self.assertEqual(movies[0]["genres"], "Animasyon")

    def test_sequel_is_not_merged(self):
        venues = [{"showtimes": [show("Film"), show("Film 3")]}]
        self.assertEqual(len(cinema.merge_movies([{"title": "Film"}, {"title": "Film 3"}], venues)), 2)

    def test_cinefora_takes_facts_only_and_skips_past(self):
        class Pages:
            def get(self, url, limit=0):
                if url.endswith("branches"):
                    return json.dumps([{"_id": "b", "slug": "sube"}])
                if url.endswith("movies"):
                    return json.dumps([{"_id": "m", "title": "Film", "synopsis": "KOPYALANMAZ", "poster": "https://p"}])
                if url.endswith("pages"):
                    return json.dumps([{"slug": "sube-bilet-fiyatlari", "content": "<td>2D Sinema</td> Tam 160 TL 2D Sinema Öğrenci 150 TL"}])
                row = {"movie_id": "m", "branch_id": "b", "is_active": True, "show_time": "11:00", "format": "2D"}
                return json.dumps([dict(row, show_date=TODAY), dict(row, show_date="2029-01-01")])

        venue = {"external_id": "v", "feed": {"branch": "sube"}}
        showtimes, movies = cinema.cinefora(Pages(), [venue], TODAY)
        self.assertEqual(len(showtimes["v"]), 1)
        self.assertEqual(showtimes["v"][0]["price"], 160)
        self.assertNotIn("overview", movies[0])
        self.assertNotIn("poster_url", movies[0])


if __name__ == "__main__":
    unittest.main()
