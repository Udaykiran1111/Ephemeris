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


if __name__ == "__main__":
    unittest.main()
