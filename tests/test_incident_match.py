"""Object-page incident text (Step 8b): shown only when the retrieved record names the object."""
import unittest
from unittest import mock

import backend.rag as rag

SJ21 = next(i["text"] for i in rag.SEED_INCIDENTS if i["id"] == "sj-21-2022")
NUDOL = next(i["text"] for i in rag.SEED_INCIDENTS if i["id"] == "nudol-2021")


class Mentions(unittest.TestCase):
    def test_named_object_matches(self):
        self.assertTrue(rag.incident_mentions_entity(SJ21, "SJ-21", 49330))
        self.assertTrue(rag.incident_mentions_entity(SJ21, "SHIJIAN-21 (SJ-21)", 49330))
        self.assertTrue(rag.incident_mentions_entity(NUDOL, "COSMOS 1408", 13552))   # SATCAT spelling
        self.assertTrue(rag.incident_mentions_entity(SJ21, "COMPASS-G2", 34779))
        self.assertTrue(rag.incident_mentions_entity(NUDOL, "KOSMOS 1408", 13552))

    def test_unrelated_objects_do_not_match(self):
        for name, norad in (("ISS (ZARYA)", 25544), ("STARLINK-1234", 45000), ("SJ-6", 30000),
                            ("TJS-3", 44000)):
            self.assertFalse(rag.incident_mentions_entity(SJ21, name, norad), name)

    def test_norad_id_matches_whole_number_only(self):
        self.assertTrue(rag.incident_mentions_entity("Object 25544 manoeuvred.", "X", 25544))
        self.assertFalse(rag.incident_mentions_entity("Object 125544 manoeuvred.", "X", 25544))

    def test_semantic_hit_without_mention_is_dropped(self):
        hits = [{"id": "sj-21-2022", "text": SJ21, "distance": 0.4, "metadata": {}}]
        with mock.patch.object(rag, "retrieve_similar", return_value=hits):
            self.assertIsNone(rag.incident_for_entity(object(), "BEIDOU-3 G2", 45807))
            self.assertEqual(rag.incident_for_entity(object(), "SJ-21", 49330)["id"], "sj-21-2022")


class Sources(unittest.TestCase):
    def test_every_seed_record_has_a_source_entry(self):
        self.assertEqual({i["id"] for i in rag.SEED_INCIDENTS}, set(rag.INCIDENT_SOURCES))
        for url in filter(None, rag.INCIDENT_SOURCES.values()):
            self.assertTrue(url.startswith("https://"), url)

    def test_hits_carry_source_or_none(self):
        res = {"ids": [["china-asat-2007", "sj-21-2022"]], "documents": [["a", "b"]],
               "metadatas": [[{}, {}]], "distances": [[0.2, 0.3]]}
        hits = rag.filter_relevant(res, 0.55)
        self.assertTrue(hits[0]["source_url"].startswith("https://en.wikipedia.org/"))
        self.assertIsNone(hits[1]["source_url"])


if __name__ == "__main__":
    unittest.main()
