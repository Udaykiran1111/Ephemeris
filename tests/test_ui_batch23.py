"""UI Batches 2 and 3 (frontend only): search first, filter and freshness chips from /catalog/counts, the
object inspector, scrubber play/speeds with real-event ticks only, rail shortcuts, alert-pill wording, the
data-sources panel, and the atmosphere rim. Static checks of the source and, when present, the build."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"


def read(rel: str) -> str:
    return (SRC / rel).read_text(encoding="utf-8")


class SearchFirst(unittest.TestCase):
    def test_search_is_the_first_control_in_the_objects_panel(self):
        s = read("components/shell/ObjectsPanel.tsx")
        body = s[s.index("{open && ("):]
        self.assertLess(body.index('id="object-search"'), body.index('role="radiogroup"'))


class FilterChips(unittest.TestCase):
    def test_chip_set_and_sources(self):
        s = read("lib/globalFilters.ts")
        for label in ('"All"', '"Active"', '"Debris"', '"Rocket bodies"', '"Constellations"'):
            self.assertIn(f"label: {label}", s)
        self.assertIn("counts.tiers[chip.countTier]", s)            # counts only from /catalog/counts
        self.assertIn("by_type[chip.objectType]", s)
        # Constellations: defined in /catalog/counts since 2026-12-06 (tier "constellations"); filtered on the server
        self.assertRegex(s, r'id: "constellations".*countTier: "constellations", group: "constellations".*available: true')

    def test_chip_colours_come_from_object_colors(self):
        p = read("components/shell/ObjectsPanel.tsx")
        self.assertIn('from "../../lib/objectColors"', p)
        self.assertNotRegex(p, r"#[0-9a-fA-F]{6}")                  # no hard-coded hex in the panel

    def test_freshness_chips_use_counts_definitions(self):
        s = read("lib/globalFilters.ts")
        self.assertIn("with_current_elements", s)
        self.assertIn("with_stale_elements + tier.without_elements", s)
        self.assertIn("current_element_max_age_days", s)
        p = read("components/shell/ObjectsPanel.tsx")
        self.assertIn("Fresh (element set", p)
        self.assertIn("Stale / none", p)

    def test_type_chips_filter_on_the_server(self):
        d = read("pages/Dashboard.tsx")
        self.assertIn("fetchBulkPositions(chipObjectType, 20000", d)
        self.assertIn("useCatalogCounts()", d)


class Inspector(unittest.TestCase):
    def test_inspector_shows_epoch_age_and_source_without_probability(self):
        s = read("components/shell/SidePanel.tsx")
        block = s[s.index("function Inspector"):s.index("function useAlertMonitor")]
        for needle in ("Element-set epoch", "Epoch age", "Element-set source", "tle_age_hours"):
            self.assertIn(needle, block)
        self.assertNotRegex(block.lower(), r"probab|\bpc\b|collision risk")


class Scrubber(unittest.TestCase):
    def test_play_pause_and_speeds(self):
        s = read("components/shell/TimeScrubber.tsx")
        self.assertIn("export const SPEEDS = [1, 10, 100] as const", s)
        self.assertIn('aria-label={playing ? "Pause" : "Play"}', s)
        self.assertIn("speed * 1000", s)                             # one step per second at every speed
        self.assertIn("}, 1000);", s)

    def test_ticks_only_from_real_records(self):
        s = read("components/shell/TimeScrubber.tsx")
        self.assertIn("events = []", s)                              # nothing passed -> nothing drawn
        code = "\n".join(l for l in s.splitlines() if not l.strip().startswith(("*", "/*", "//")))
        self.assertNotRegex(code.lower(), r"placeholder|demo|mock|fake")
        d = read("pages/Dashboard.tsx")
        for src in ("fetchRecentAlerts(48", "listScreens(50)", "listSavedSweepsV2()"):
            self.assertIn(src, d)


class RailShortcuts(unittest.TestCase):
    def test_every_tool_has_a_shortcut_in_its_tooltip(self):
        s = read("components/shell/IconRail.tsx")
        m = re.search(r"export const SHORTCUTS: Record<RailView, string> = \{(.*?)\};", s, re.S)
        keys = dict(re.findall(r"(\w+): \"(\w)\"", m.group(1)))
        self.assertEqual(set(keys), {"object", "alerts", "assistant", "plan", "sources"})
        self.assertEqual(len(set(keys.values())), len(keys))         # no duplicate keys
        self.assertIn('role="tooltip"', s)
        self.assertIn("<kbd", s)
        self.assertIn("aria-keyshortcuts={SHORTCUTS[v]}", s)
        self.assertIn("isTyping(e.target)", s)                       # never steals keys from the search box


class AlertPills(unittest.TestCase):
    def test_wording(self):
        s = read("lib/alertWording.ts")
        self.assertIn('INSIDE_SCREENING_RADIUS = "inside screening radius"', s)
        for f in ("components/AlertsPanel.tsx", "components/shell/SidePanel.tsx", "components/StatusFooter.tsx"):
            self.assertIn("screeningPill(", read(f), f)

    def test_no_probability_shown_in_alert_ui(self):
        for f in ("components/AlertsPanel.tsx", "components/shell/SidePanel.tsx", "components/StatusFooter.tsx",
                  "lib/alertWording.ts"):
            text = read(f)
            for line in text.splitlines():
                low = line.lower()
                if "probab" in low and not re.search(r"\bno\b|never|not\b", low):
                    self.fail(f"{f}: probability wording: {line.strip()}")


class DataSources(unittest.TestCase):
    def test_panel_content(self):
        s = read("components/shell/DataSourcesPanel.tsx")
        self.assertIn('"Not for safety-of-life use."', s)
        for name in ("CelesTrak", "NASA imagery", "Blue Marble", "Black Marble", "Space-Track"):
            self.assertIn(name, s)
        self.assertIn("fetchIngestionStatus()", s)                   # freshness from the ingestion ledger
        self.assertIn("{isOwnerScope && (", s)                       # Space-Track only for the owner scope
        self.assertNotRegex(s, r"https?://")                         # plain-text attribution; nothing fetched

    def test_rail_opens_it(self):
        self.assertIn('view === "sources"', read("components/shell/SidePanel.tsx"))
        self.assertIn('"sources"', read("components/shell/IconRail.tsx"))


class AtmosphereRim(unittest.TestCase):
    def test_rim_glow_present_on_the_workspace_globe(self):
        g = read("components/Globe.tsx")
        self.assertIn("ATMOSPHERE_FRAGMENT", g)
        self.assertIn("THREE.AdditiveBlending", g)


if __name__ == "__main__":
    unittest.main()
