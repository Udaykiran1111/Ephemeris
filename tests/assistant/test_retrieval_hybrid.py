"""Step 13: hybrid retrieval (distance + lexical evidence), object-ID matching, evaluation scoring.
Offline: no embedding model, no database, no LLM."""
import asyncio
import json
import os
import unittest
from unittest import mock

os.environ.setdefault("DATABASE_URL", "postgresql://offline-test/unused")

import backend.assistant as A  # noqa: E402
import backend.rag as rag  # noqa: E402
from backend.assistant_eval import EVAL_FILE, load_eval, score, source_matches  # noqa: E402

DOCS = {d["id"]: d["text"] for d in rag.SEED_INCIDENTS}
DISTINCT = rag.distinctive_terms(list(DOCS.values()))
STRICT, LOOSE = rag.RAG_MAX_DISTANCE_DEFAULT, rag.RAG_LOOSE_DISTANCE_DEFAULT


def judge(q, doc_id, d):
    return rag.judge_hit(q, DOCS[doc_id], d, DISTINCT, STRICT, LOOSE)[0]


class Specifics(unittest.TestCase):
    def test_names_and_numbers(self):
        self.assertEqual(rag.query_specifics("Tell me about Kosmos 1408"), ["cosmos", "1408"])
        self.assertEqual(rag.query_specifics("Did North Korea test an anti-satellite weapon in 2015?"),
                         ["north", "korea", "2015"])
        self.assertEqual(rag.query_specifics("What ASAT tests created debris?"), [])
        self.assertEqual(rag.query_specifics("What happened to Fengyun-1C?"), ["fengyun", "1c"])
        self.assertEqual(rag.query_specifics("India's Mission Shakti"), ["india", "mission", "shakti"])

    def test_distinctive_terms_are_corpus_unique_and_not_generic(self):
        self.assertIn("graveyard", DISTINCT)
        self.assertIn("starlink", DISTINCT)
        self.assertNotIn("cosmos", DISTINCT)        # two records mention Kosmos
        self.assertNotIn("debris", DISTINCT)        # generic domain word


class JudgeHit(unittest.TestCase):
    """Distances are the measured all-MiniLM-L6-v2 values from the Step 13 evaluation."""

    def test_unanswerable_questions_close_in_embedding_space_are_rejected(self):
        self.assertFalse(judge("Did North Korea test an anti-satellite weapon in 2015?", "nudol-2021", 0.399))
        self.assertFalse(judge("Did the USA test an ASAT weapon in 2008?", "nudol-2021", 0.522))
        self.assertFalse(judge("Tell me about India's Mission Shakti ASAT test in 2019.", "nudol-2021", 0.618))
        self.assertFalse(judge("What debris did the 2009 Iridium-Cosmos collision create?", "china-asat-2007", 0.593))
        self.assertFalse(judge("Who won the 2022 football World Cup?", "sj-21-2022", 0.813))

    def test_answerable_questions_beyond_the_old_cutoff_are_accepted(self):
        self.assertTrue(judge("Tell me about Kosmos 1408", "nudol-2021", 0.582))
        self.assertTrue(judge("What happened to Fengyun-1C?", "china-asat-2007", 0.618))
        self.assertTrue(judge("Has any satellite towed a dead satellite to a graveyard orbit?", "sj-21-2022", 0.555))
        self.assertTrue(judge("Which satellites shadowed USA 245?", "kosmos-2542-2543-2019-2020", 0.385))

    def test_a_shared_name_does_not_pick_the_wrong_record(self):
        self.assertFalse(judge("Tell me about Kosmos 1408", "kosmos-2542-2543-2019-2020", 0.590))
        self.assertFalse(judge("Which satellites shadowed USA 245?", "nudol-2021", 0.574))

    def test_generic_question_needs_the_strict_cutoff(self):
        self.assertTrue(judge("What ASAT tests created debris?", "china-asat-2007", 0.471))
        self.assertFalse(judge("What ASAT tests created debris?", "nudol-2021", 0.574))

    def test_loose_cutoff_is_a_hard_ceiling(self):
        self.assertFalse(judge("Tell me about Kosmos 1408", "nudol-2021", 0.80))
        self.assertFalse(rag.judge_hit("x", "x", None, DISTINCT, STRICT, LOOSE)[0])

    def test_retrieve_relevant_applies_the_judge(self):
        col = mock.Mock()
        col.count.return_value = 5
        col.get.return_value = {"documents": list(DOCS.values())}
        col.query.return_value = {"ids": [["nudol-2021"]], "documents": [[DOCS["nudol-2021"]]],
                                  "metadatas": [[{}]], "distances": [[0.399]]}
        rag._distinct_cache.clear()
        with mock.patch.object(rag, "HAS_CHROMADB", True), mock.patch.object(rag, "get_collection", return_value=col):
            self.assertEqual(rag.retrieve_relevant(object(), "Did North Korea test an ASAT weapon in 2015?"), [])
            col.query.return_value["distances"] = [[0.582]]
            hits = rag.retrieve_relevant(object(), "Tell me about Kosmos 1408")
        self.assertEqual([h["id"] for h in hits], ["nudol-2021"])
        self.assertIn("shares cosmos, 1408", hits[0]["match_reason"])


class ObjectMatching(unittest.TestCase):
    def test_explicit_norad_ids(self):
        self.assertEqual(A.explicit_norad_id("What is NORAD 25544?"), 25544)
        self.assertEqual(A.explicit_norad_id("Show NORAD ID 20580"), 20580)
        self.assertEqual(A.explicit_norad_id("norad catalog number 5"), 5)
        self.assertEqual(A.explicit_norad_id("What is satellite 48274?"), 48274)
        self.assertEqual(A.explicit_norad_id("Look up 43013"), 43013)

    def test_years_short_numbers_and_alert_ids_are_not_objects(self):
        self.assertIsNone(A.explicit_norad_id("Who won the 2022 World Cup?"))
        self.assertIsNone(A.explicit_norad_id("Tell me about XQZ-PRIME-77"))
        self.assertIsNone(A.explicit_norad_id("explain alert 431395"))
        self.assertIsNone(A.explicit_norad_id("what about case #12345"))
        self.assertIsNone(A.explicit_norad_id("the value 12345.6 km"))

    def test_name_candidates_and_normalisation(self):
        self.assertEqual(A.object_name_candidate("Tell me about TIANGONG-2"), "TIANGONG-2")
        self.assertEqual(A.object_name_candidate("What is CSS (TIANHE)?"), "CSS (TIANHE)")
        self.assertEqual(A.object_name_candidate("tell me about the ISS"), "ISS")
        self.assertIsNone(A.object_name_candidate("Were any maneuvers detected?"))
        self.assertEqual(A.normalize_object_name("Kosmos-1408"), "cosmos 1408")
        self.assertEqual(A.normalize_object_name("Fengyun-1C"), "fengyun 1c")

    def test_chinese_space_station_no_longer_returns_the_iss(self):
        class Conn:
            sql = []

            async def fetch(self, sql, *args):
                self.sql.append((sql, args))
                return []
        conn = Conn()
        with mock.patch.object(A, "retrieve_relevant", return_value=[]), \
             mock.patch.object(A, "get_chroma_client", return_value=object()):
            out = asyncio.run(A._ask_mock(conn, "Tell me about the Chinese space station"))
        self.assertEqual(out["answer"], A.NOT_FOUND)
        self.assertFalse(any(25544 in args for _sql, args in conn.sql))


class EvaluationSet(unittest.TestCase):
    def test_eval_file_is_well_formed(self):
        for path, n in ((EVAL_FILE, 25), (EVAL_FILE.with_name("assistant_eval_holdout.json"), 14)):
            items = load_eval(path)
            self.assertEqual(len(items), n)
            self.assertEqual(len({i["id"] for i in items}), n)
            for i in items:
                self.assertIn(i["expect"], ("found", "not_found"))
                if i["expect"] == "found":
                    self.assertTrue(i["expect_sources_any"])
        kinds = {i["kind"] for i in load_eval()}
        self.assertTrue({"object", "incident", "data", "off_topic", "near_topic"} <= kinds)

    def test_scoring_counts_a_wrong_source_as_false_positive(self):
        items = [{"id": "a", "expect": "found", "expect_sources_any": ["NORAD 1"]},
                 {"id": "b", "expect": "found", "expect_sources_any": ["alert #*"]},
                 {"id": "c", "expect": "not_found"},
                 {"id": "d", "expect": "found", "expect_sources_any": ["NORAD 2"]}]
        res = {"a": {"grounded": True, "sources": ["NORAD 9"]}, "b": {"grounded": True, "sources": ["alert #7"]},
               "c": {"grounded": True, "sources": ["incident:x"]}, "d": {"grounded": False, "sources": []}}
        s = score(items, res)
        self.assertEqual((s["tp"], s["fp"], s["fn"], s["tn"]), (1, 2, 2, 0))
        self.assertEqual(s["precision"], round(1 / 3, 3))
        self.assertTrue(source_matches(["alert #*"], ["alert #12"]))

    def test_recorded_before_after_results(self):
        """The committed evaluation reports must keep matching the documented numbers."""
        root = EVAL_FILE.parents[2] / "docs" / "internal" / "step13_rag_eval.json"
        rep = json.loads(root.read_text(encoding="utf-8"))
        self.assertEqual(rep["main"]["before"]["correct"], 16)
        self.assertEqual(rep["main"]["after"]["correct"], 25)
        self.assertEqual(rep["holdout"]["after"]["fp"], 1)


if __name__ == "__main__":
    unittest.main()


class Step14Aliases(unittest.TestCase):
    def test_alias_table_is_small_and_exact(self):
        from backend.object_aliases import MAX_ALIASES, OBJECT_ALIASES, alias_norad_id
        self.assertLessEqual(len(OBJECT_ALIASES), MAX_ALIASES)
        self.assertEqual(alias_norad_id("the Hubble Space Telescope"), 20580)
        self.assertEqual(alias_norad_id("Space Station"), 25544)
        self.assertEqual(alias_norad_id("Chinese space station"), 48274)
        self.assertEqual(alias_norad_id("Tiangong"), 48274)
        self.assertIsNone(alias_norad_id("Hubble images"))           # whole-name match only
        self.assertIsNone(alias_norad_id(None))

    def test_alias_is_used_by_the_entity_tool(self):
        class Conn:
            def __init__(self):
                self.calls = []

            async def fetch(self, sql, *args):
                self.calls.append(args)
                return [{"norad_id": args[0], "name": "HST"}] if args and args[0] == 20580 else []
        conn = Conn()
        out, desc = asyncio.run(A._execute_tool(conn, A.TOOL_ENTITY_NAME, {"name": "Hubble"}))
        self.assertIn("20580", out)
        self.assertIn("alias NORAD 20580", desc)

    def test_llm_name_lookup_spells_kosmos_as_cosmos(self):
        class Conn:
            args = None

            async def fetch(self, sql, *args):
                Conn.args = args
                return []
        asyncio.run(A._execute_entity_details(Conn(), None, "Kosmos 1408"))
        self.assertEqual(Conn.args, ("%COSMOS 1408%",))

    def test_llm_harness_stops_at_the_cap(self):
        from backend.assistant_eval import CallBudget
        b = CallBudget(2)
        b.take(); b.take()
        with self.assertRaises(RuntimeError):
            b.take()


class Step16IncidentWording(unittest.TestCase):
    """An answer resting only on curated incidents says 'The records I have match these', never
    'Ephemeris records show'."""

    def trace(self, *calls):
        t = A.ToolTrace()
        for name, payload in calls:
            t.record(name, {}, json.dumps(payload))
        return t

    def test_incident_only_answers_are_reworded(self):
        t = self.trace((A.SEARCH_TOOL_NAME, [{"id": "nudol-2021", "text": "x"}]))
        out = A.finalize_answer("Ephemeris records show that Russia destroyed Kosmos 1408 in 2021.", [], [], t)
        self.assertTrue(out["answer"].startswith("The records I have match these: Russia destroyed"))
        self.assertNotIn("Ephemeris records show", out["answer"])
        out = A.finalize_answer("According to Ephemeris records, the debris forced ISS shelter.", [], [], t)
        self.assertTrue(out["answer"].startswith("The records I have match these: The debris"))

    def test_catalogue_answers_keep_their_wording(self):
        t = self.trace((A.SEARCH_TOOL_NAME, [{"id": "nudol-2021", "text": "x"}]),
                       (A.TOOL_ENTITY_NAME, [{"norad_id": 25544, "name": "ISS (ZARYA)"}]))
        out = A.finalize_answer("Ephemeris records show NORAD 25544 is ISS (ZARYA).", [], [], t)
        self.assertTrue(out["answer"].startswith("Ephemeris records show NORAD 25544"))

    def test_not_found_is_untouched(self):
        t = self.trace((A.SEARCH_TOOL_NAME, []))
        self.assertEqual(A.finalize_answer("x", [], [], t)["answer"], A.NOT_FOUND)

    def test_offline_path_uses_the_wording(self):
        class Conn:
            async def fetch(self, sql, *args):
                return []
        hit = {"id": "nudol-2021", "text": "Russia tested a Nudol ASAT. More.", "distance": 0.4}
        with mock.patch.object(A, "retrieve_relevant", return_value=[hit]), \
             mock.patch.object(A, "get_chroma_client", return_value=object()):
            out = asyncio.run(A._ask_mock(Conn(), "did russia shoot down a satellite in 2021"))
        self.assertTrue(out["answer"].startswith("The records I have match these:"), out["answer"])
