"""Place suggestions for the origin and destination fields."""
from django.test import SimpleTestCase, override_settings

from .support import FakeTomTom, fixture, fixture_bytes


@override_settings(TOMTOM_API_KEY="test-key")
class Places(SimpleTestCase):
    def get(self, fake, q):
        with fake.patch():
            return self.client.get("/api/places", {"q": q})

    def test_partial_name_suggests_places(self):
        fake = FakeTomTom(fixture_bytes("places_partial.json"))
        response = self.get(fake, "Denv")
        self.assertEqual(response.status_code, 200)
        places = response.json()["places"]
        first = fixture("places_partial.json")["results"][0]
        self.assertEqual(places[0], {"label": "Denver, CO", "lat": round(first["position"]["lat"], 5),
                                     "lon": round(first["position"]["lon"], 5), "kind": "Municipality"})
        self.assertLessEqual(len(places), 6)
        p = fake.params()
        self.assertEqual((p["typeahead"], p["countrySet"], p["idxSet"]), ("true", "US", "Geo,PAD,Addr,Str"))

    def test_cross_streets_and_counties_are_left_out(self):
        # The mixed fixture holds Denver as a municipality, a county, a
        # neighbourhood and two cross streets.
        places = self.get(FakeTomTom(fixture_bytes("places_mixed.json")), "Denver, CO").json()["places"]
        self.assertEqual([p["kind"] for p in places], ["Municipality", "Neighbourhood"])
        self.assertEqual([p["label"] for p in places], ["Denver, CO", "Downtown Denver, Denver, CO"])

    def test_query_too_short_makes_no_call(self):
        fake = FakeTomTom()
        response = self.get(fake, "D")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(fake.urls, [])
