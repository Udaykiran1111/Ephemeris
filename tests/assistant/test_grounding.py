"""Assistant answers 'Not found' instead of inventing narrative. Offline: fake DB, fake RAG, fake LLM."""
import asyncio
import json
import os
import sys
import types
import unittest
from datetime import date
from unittest import mock

os.environ.setdefault("DATABASE_URL", "postgresql://offline-test/unused")

import backend.assistant as A  # noqa: E402
import backend.rag as rag  # noqa: E402

INVENTED = ("Russia's 2021 Nudol test (defunct Kosmos 1408 destruction) generated trackable LEO debris, "
            "and China's SJ-21 towed a Compass G2 satellite.")
FORBIDDEN = ("Nudol", "Kosmos 1408", "SJ-21", "Fengyun", "Kosmos-2542", "stable low Earth orbit")


def run(c):
    return asyncio.run(c)


class Conn:
    """Answers entity / alert / case queries from fixed rows; records SQL."""

    def __init__(self, entities=(), alerts=(), cases=()):
        self.entities, self.alerts, self.cases, self.sql = list(entities), list(alerts), list(cases), []

    async def fetch(self, sql, *args):
        self.sql.append(sql)
        if "FROM entities" in sql and "regexp_replace" in sql:      # exact catalogue-name lookup
            names = lambda e: {A.normalize_object_name(e["name"]), A.normalize_object_name(e["name"].split("(")[0])}
            return [e for e in self.entities if args[0] in names(e)]
        if "FROM entities" in sql:
            return [e for e in self.entities if not args or e["norad_id"] == args[0] or isinstance(args[0], str)]
        if "FROM alerts" in sql:
            return self.alerts
        if "FROM cases" in sql:
            return self.cases
        return []


ISS = {"id": 1, "norad_id": 25544, "name": "ISS (ZARYA)", "object_type": "payload", "country": "ISS",
       "launch_date": date(1998, 11, 20), "first_seen": None, "last_seen": None, "metadata": {}}
HIT = {"id": "nudol-2021", "text": "Russia conducted a direct-ascent ASAT test on November 15, 2021. More text.",
       "metadata": {"type": "debris_event"}, "distance": 0.31}


class RelevanceCutoff(unittest.TestCase):
    def test_filter_drops_far_and_unscored_hits(self):
        res = {"ids": [["a", "b", "c"]], "documents": [["A", "B", "C"]],
               "metadatas": [[{}, {}, {}]], "distances": [[0.30, 0.56, None]]}
        self.assertEqual([h["id"] for h in rag.filter_relevant(res, 0.55)], ["a"])
        self.assertEqual(rag.filter_relevant({"ids": [["a"]], "documents": [["A"]], "metadatas": [[{}]]}, 0.55), [])

    def test_default_cutoff_and_override(self):
        with mock.patch.dict(os.environ, {"RAG_MAX_DISTANCE": "0.7"}):
            self.assertEqual(rag.rag_max_distance(), 0.7)
        with mock.patch.dict(os.environ, {"RAG_MAX_DISTANCE": "junk"}):
            self.assertEqual(rag.rag_max_distance(), rag.RAG_MAX_DISTANCE_DEFAULT)

    def test_retrieve_similar_applies_cutoff(self):
        col = mock.Mock()
        col.query.return_value = {"ids": [["x", "y"]], "documents": [["X", "Y"]], "metadatas": [[{}, {}]],
                                  "distances": [[0.4, 0.9]]}
        with mock.patch.object(rag, "HAS_CHROMADB", True), mock.patch.object(rag, "get_collection", return_value=col):
            self.assertEqual([h["id"] for h in rag.retrieve_similar(object(), "asat")], ["x"])
            self.assertEqual(rag.retrieve_similar(object(), "   "), [])


class FinalizeContract(unittest.TestCase):
    def test_no_tool_call_is_not_found(self):
        out = A.finalize_answer(INVENTED, [], [], A.ToolTrace())
        self.assertEqual((out["answer"], out["grounded"]), (A.NO_LOOKUP, False))

    def test_all_empty_results_discard_model_text(self):
        t = A.ToolTrace()
        t.record(A.SEARCH_TOOL_NAME, {"query": "debris"}, "[]")
        t.record(A.TOOL_ENTITY_NAME, {"norad_id": 1}, json.dumps({"error": "boom"}))
        out = A.finalize_answer(INVENTED, ["q"], [], t)
        self.assertEqual(out["answer"], A.NOT_FOUND)
        self.assertFalse(out["grounded"])

    def test_grounded_answer_cites_sources_and_flags_unknown_ids(self):
        t = A.ToolTrace()
        t.record(A.TOOL_ENTITY_NAME, {"norad_id": 25544}, json.dumps([{"norad_id": 25544, "name": "ISS"}]))
        out = A.finalize_answer("ISS is NORAD 25544; it docked with 99999.", [], [], t)
        self.assertTrue(out["grounded"])
        self.assertIn("Sources: NORAD 25544", out["answer"])
        self.assertIn("not found in the retrieved records: 99999", out["answer"])
        self.assertNotIn("25544.", out["answer"].split("Note:")[1])


class OfflineResolver(unittest.TestCase):
    def ask(self, q, conn=None, hits=()):
        with mock.patch.object(A, "retrieve_relevant", return_value=list(hits)), \
             mock.patch.object(A, "get_chroma_client", return_value=object()):
            return run(A._ask_mock(conn or Conn(), q))

    def test_iss_answer_is_record_only(self):
        out = self.ask("What is the ISS?", Conn(entities=[ISS]))
        self.assertIn("ISS (ZARYA) (NORAD 25544)", out["answer"])
        self.assertTrue(out["grounded"])
        for f in FORBIDDEN:
            self.assertNotIn(f, out["answer"])

    def test_unknown_object_is_not_found(self):
        out = self.ask("tell me about norad 424242", Conn())
        self.assertEqual(out["answer"], A.NOT_FOUND)

    def test_substring_no_longer_triggers_iss(self):
        out = self.ask("what is the mission issue?", Conn(entities=[ISS]))
        # Step 13: every question is now looked up (exact name + incident search), so an unmatched one is
        # an honest NOT_FOUND rather than the help text; the ISS must still not be triggered.
        self.assertEqual(out["answer"], A.NOT_FOUND)
        self.assertNotIn("NORAD 25544", out["sources"])

    def test_debris_without_relevant_retrieval_is_not_found(self):
        out = self.ask("Tell me about debris fields", hits=[])
        self.assertEqual(out["answer"], A.NOT_FOUND)
        for f in FORBIDDEN:
            self.assertNotIn(f, out["answer"])

    def test_debris_with_retrieval_quotes_only_the_record(self):
        out = self.ask("ASAT debris events", hits=[HIT])
        self.assertIn("[nudol-2021] Russia conducted a direct-ascent ASAT test on November 15, 2021.", out["answer"])
        self.assertNotIn("More text", out["answer"])
        self.assertIn("incident:nudol-2021", out["sources"])
        self.assertNotIn("Kosmos 1408", out["answer"])

    def test_alerts_use_default_view_and_not_found_when_empty(self):
        conn = Conn()
        out = self.ask("any active alerts?", conn)
        self.assertEqual(out["answer"], A.NOT_FOUND)
        sql = " ".join(conn.sql)
        self.assertIn("suppressed_reason IS NULL", sql)
        self.assertIn("'critical', 'high'", sql)
        conn = Conn(alerts=[{"id": 7, "rule": "orbit_decay_anomaly", "severity": "high",
                             "entity_name": "OBJ", "norad_id": 12345}])
        out = self.ask("any active alerts?", conn)
        self.assertIn("alert #7 (high, orbit_decay_anomaly)", out["answer"])
        self.assertIn("alert #7", out["sources"])


class LlmPathDiscardsInvention(unittest.TestCase):
    """A model that invents history after an empty tool result must be overridden."""

    def test_anthropic_loop(self):
        tool_use = types.SimpleNamespace(type="tool_use", id="t1", name=A.SEARCH_TOOL_NAME,
                                         input={"query": "ASAT debris"})
        first = types.SimpleNamespace(content=[tool_use])
        final = types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text=INVENTED)])
        client = mock.Mock()
        client.messages.create.side_effect = [first, final]
        fake_mod = types.ModuleType("anthropic")
        fake_mod.Anthropic = mock.Mock(return_value=client)
        with mock.patch.dict(sys.modules, {"anthropic": fake_mod}), \
             mock.patch.object(A, "retrieve_relevant", return_value=[]), \
             mock.patch.object(A, "get_chroma_client", return_value=object()):
            out = run(A._ask_anthropic(Conn(), "What ASAT events created debris?", "key"))
        self.assertEqual(out["answer"], A.NOT_FOUND)
        self.assertFalse(out["grounded"])
        self.assertEqual(out["queries_run"], ["search_incidents(query=ASAT debris)"])

    def test_model_answering_without_any_tool(self):
        final = types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text=INVENTED)])
        client = mock.Mock()
        client.messages.create.return_value = final
        fake_mod = types.ModuleType("anthropic")
        fake_mod.Anthropic = mock.Mock(return_value=client)
        with mock.patch.dict(sys.modules, {"anthropic": fake_mod}):
            out = run(A._ask_anthropic(Conn(), "Tell me about Kosmos 1408", "key"))
        self.assertEqual(out["answer"], A.NO_LOOKUP)


class ApiContract(unittest.TestCase):
    def test_response_model_carries_grounding(self):
        from backend.routers.assistant import AskResponse
        r = AskResponse(answer=A.NOT_FOUND, queries_run=[], incidents_retrieved=[])
        self.assertEqual((r.grounded, r.sources), (False, []))


if __name__ == "__main__":
    unittest.main()


class ManeuverQuestions(unittest.TestCase):
    def ask(self, q, conn):
        with mock.patch.object(A, "retrieve_relevant", return_value=[HIT]), \
             mock.patch.object(A, "get_chroma_client", return_value=object()):
            return run(A._ask_mock(conn, q))

    def test_detected_maneuvers_come_from_experimental_alerts_not_corpus(self):
        conn = Conn(alerts=[{"id": 9, "rule": "maneuver_detected", "severity": "medium", "trigger_value": 0.2,
                             "entity_name": "STARLINK-1", "norad_id": 44713}])
        out = self.ask("maneuver detected on starlink?", conn)
        self.assertIn("EXPERIMENTAL", out["answer"])
        self.assertIn("alert #9 on STARLINK-1 (NORAD 44713), 0.200 deg/day", out["answer"])
        self.assertNotIn("incident:", " ".join(out["sources"]))
        self.assertTrue(any("rule = $2" in s for s in conn.sql))

    def test_no_maneuver_alerts_is_not_found(self):
        self.assertEqual(self.ask("any maneuvers detected?", Conn())["answer"], A.NOT_FOUND)
