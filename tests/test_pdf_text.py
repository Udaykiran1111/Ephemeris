"""Security audit S-03: user text cannot inject ReportLab markup into PDFs (local image read, links, callbacks,
report-breaking markup). Offline."""
import os
import re
import struct
import tempfile
import unittest
import zlib
from datetime import datetime, timezone
from pathlib import Path

from backend.case_report import _build_case_report_pdf
from backend.pdf_text import SafeParagraph, esc, sanitize

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 6, tzinfo=timezone.utc)


def _png() -> bytes:
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00")) + chunk(b"IEND", b""))


def case_pdf(notes: str, created_by: str = "ana") -> bytes:
    return _build_case_report_pdf({"case": {"id": 1, "title": "t", "status": "open", "created_by": created_by,
                                            "created_at": NOW, "updated_at": NOW, "notes": notes},
                                   "alerts": [], "entity_summaries": {}})


class PdfMarkup(unittest.TestCase):
    def test_local_image_in_notes_is_not_embedded(self):
        with tempfile.TemporaryDirectory() as d:
            img = os.path.join(d, "secret.png")
            Path(img).write_bytes(_png())
            pdf = case_pdf(f'<img src="{img}" width="4" height="4"/>')
            self.assertNotIn(b"/Subtype /Image", pdf)
            pdf = case_pdf("x", created_by=f'<img src="{img}" width="4" height="4"/>')
            self.assertNotIn(b"/Subtype /Image", pdf)

    def test_broken_markup_does_not_break_the_report(self):
        for notes in ("see <b>bold", "delta-v < 2 m/s & rising", "<para><font", "</b></b>"):
            self.assertTrue(case_pdf(notes).startswith(b"%PDF"), notes)

    def test_blocked_tags_removed_formatting_kept(self):
        self.assertEqual(sanitize('<b>x</b><img src="/etc/x"/><a href="http://e">y</a><onDraw name="z"/>'),
                         "<b>x</b>y")
        self.assertEqual(esc("a<b & c>"), "a&lt;b &amp; c&gt;")
        SafeParagraph("unbalanced <b>bold")                      # must not raise

    def test_every_pdf_module_uses_safe_paragraph(self):
        for f in ("alert_report.py", "case_report.py", "reports.py", "plan/pdf_report.py"):
            src = (ROOT / "backend" / f).read_text(encoding="utf-8")
            self.assertIn("SafeParagraph as Paragraph", src, f)
            imports = " ".join(re.findall(r"from reportlab\.platypus import \(?([^)\n]*(?:\n[^)\n]*)*?)\)?\n", src))
            self.assertNotRegex(imports, r"\bParagraph\b", f)


if __name__ == "__main__":
    unittest.main()
