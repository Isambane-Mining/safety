# Copyright (c) 2026, BuFf0k and Contributors
# See license.txt

import json
from unittest.mock import patch

import frappe
from bs4 import BeautifulSoup
from frappe.tests import UnitTestCase

from safety.controllers import pdf as safety_pdf
from safety.safety.doctype.document_register import document_register as register
from safety.safety.doctype.document_register.document_wording import (
	MAX_INDENT,
	Line,
	Segment,
	dump_delta,
	lines_from_html,
	number_lines,
	parse_markdown,
	parse_wording,
	render_wording,
	to_delta,
	to_markdown,
	validate_lines,
)

EXTRA_TEST_RECORD_DEPENDENCIES = []
IGNORE_TEST_RECORD_DEPENDENCIES = []


def text(value, **attrs):
	return Segment("text", value, attrs)


def note(value):
	return Segment("note", value)


def ref(anchor, label="x"):
	return Segment("ref", {"anchor": anchor, "label": label})


SAMPLE_MARKDOWN = """# Preamble {#preamble}
1. The primary aim of discipline is to correct **unacceptable** behaviour.
    1. Labour Relations Act, 1995;^[Act No 66 of 1995.]
    - A bullet with *italic* and <u>underline</u>
    Unnumbered text under the clause.
1. See paragraph [Preamble](#preamble) of {{document_no}}.
# General
1. Escaped \\*star\\* and \\^\\[not a note] and a note with a bracket^[Section 1\\] applies.]
\\- not a bullet
"""


class UnitTestDocumentWording(UnitTestCase):
	def test_numbering_ignores_bullets_and_text(self):
		lines = [
			Line("heading"),
			Line("clause"),
			Line("bullet"),
			Line("clause", 1),
			Line("text", 1),
			Line("clause", 1),
			Line("clause"),
			Line("heading"),
			Line("clause", 2),
		]
		self.assertEqual(
			number_lines(lines), ["1", "1.1", None, "1.1.1", None, "1.1.2", "1.2", "2", "2.0.0.1"]
		)

	def test_markdown_round_trip(self):
		lines = parse_markdown(SAMPLE_MARKDOWN)
		self.assertEqual(to_markdown(lines), SAMPLE_MARKDOWN)
		self.assertEqual([line.kind for line in lines], ["heading", "clause", "clause", "bullet", "text", "clause", "heading", "clause", "text"])
		notes = [s.value for line in lines for s in line.segments if s.kind == "note"]
		self.assertEqual(notes, ["Act No 66 of 1995.", "Section 1] applies."])
		self.assertEqual(lines[-1].segments[0].value, "- not a bullet")

	def test_delta_round_trip_and_unsupported_formats_dropped(self):
		lines = parse_markdown(SAMPLE_MARKDOWN)
		self.assertEqual(to_delta(parse_wording(dump_delta(lines))), to_delta(lines))

		delta = {
			"ops": [
				{"insert": "Big", "attributes": {"size": "huge", "bold": True, "color": "red"}},
				{"insert": {"image": "x.png"}},
				{"insert": {"drw-note": "  A\tnote  "}},
				{"insert": "\n", "attributes": {"list": "bullet", "indent": 99, "align": "center"}},
			]
		}
		(line,) = parse_wording(json.dumps(delta))
		self.assertEqual((line.kind, line.indent), ("bullet", MAX_INDENT))
		self.assertEqual([(s.kind, s.value, s.attrs) for s in line.segments], [("text", "Big", {"bold": True}), ("note", "A note", {})])

	def test_validation(self):
		lines = [
			Line("clause", segments=[text("Before any heading")]),
			Line("heading", anchor="h1", segments=[text("Heading")]),
			Line("clause", segments=[ref("gone"), Segment("var", "nope")]),
			Line("text", anchor="t1", segments=[text("plain")]),
			Line("clause", segments=[ref("t1"), note("")]),
			Line("clause"),
		]
		save_errors = validate_lines(lines)
		self.assertEqual(len(save_errors), 3)  # missing ref, unknown variable, ref to unnumbered text
		submit_errors = validate_lines(lines, for_submit=True)
		self.assertTrue(any("comes before the first Heading" in e for e in submit_errors))
		self.assertTrue(any("is empty" in e and "1.3" in e for e in submit_errors))
		self.assertTrue(any("footnote" in e for e in submit_errors))

	def test_render(self):
		lines = parse_markdown(SAMPLE_MARKDOWN + "1. <b>not html</b> & co^[Second <i>note</i>]\n")
		out = render_wording(lines, {"document_no": "IS-HR-MCOP-001"})
		self.assertEqual(out.toc, [("1", "Preamble"), ("2", "General")])
		self.assertEqual(out.notes, ["Act No 66 of 1995.", "Section 1] applies.", "Second &lt;i&gt;note&lt;/i&gt;"])
		self.assertIn('<sup class="drw-fn">3</sup>', out.body)
		self.assertIn("See paragraph 1 of IS-HR-MCOP-001.", out.body)
		self.assertIn("&lt;b&gt;not html&lt;/b&gt; &amp; co", out.body)
		self.assertIn("<b>unacceptable</b>", out.body)
		# Each heading travels with the row after it.
		self.assertEqual(out.body.count('class="drw-keep"'), 2)
		soup = BeautifulSoup(out.body, "html.parser")
		self.assertEqual(soup.select(".drw-keep .drw-heading .drw-num")[0].text, "1.")
		self.assertEqual(soup.select(".drw-keep .drw-clause .drw-num")[0].text, "1.1")

	def test_render_empty(self):
		out = render_wording([])
		self.assertEqual((out.body, out.toc, out.notes), ("", [], []))


class UnitTestLegacyImport(UnitTestCase):
	def test_manually_numbered_word_paste(self):
		source = """<div class="ql-editor read-mode">
			<table><tr><td>POLICY</td></tr></table><p>TABLE OF CONTENTS</p><p><br></p>
			<h2>1. PREAMBLE</h2>
			<p>1.1. The aim of this policy.</p>
			<p>1.2. Legislation:</p>
			<p>1.2.1. The Companies Act, 2008;² and</p>
			<p>Unnumbered remark.</p>
			<h2>2. FOOTNOTES</h2>
			<p>¹ Unused.</p>
			<p>² Companies Act 71 of 2008.<br></p>
		</div>"""
		md = to_markdown(lines_from_html(source))
		self.assertEqual(
			md,
			"# PREAMBLE\n"
			"1. The aim of this policy.\n"
			"1. Legislation:\n"
			"    1. The Companies Act, 2008;^[Companies Act 71 of 2008.] and\n"
			"Unnumbered remark.\n",
		)

	def test_quill_lists_and_linked_footnotes(self):
		source = """<h1>Legal Framework</h1>
			<ul><li data-list="bullet"><span class="ql-ui"></span>PDA<a href="#_ftn1">[1]</a>;</li></ul>
			<ol><li data-list="ordered" class="ql-indent-1"><span class="ql-ui"></span><strong>First</strong></li>
			<li data-list="ordered" class="ql-indent-2"><span class="ql-ui"></span>Nested</li>
			<li data-list="ordered" class="ql-indent-1"><span class="ql-ui"></span><br></li></ol>
			<p><a href="#_ftnref1">[1]</a> Act No 26 of 2000, <em>the PDA</em></p>"""
		md = to_markdown(lines_from_html(source))
		self.assertEqual(
			md,
			"# Legal Framework\n"
			"- PDA^[Act No 26 of 2000, the PDA];\n"
			"1. **First**\n"
			"    1. Nested\n",
		)


class UnitTestDocumentRegister(UnitTestCase):
	def test_revision_numbers(self):
		existing = {"IS-HR-POL-001", "IS-SHEQ-SP-001"}
		with patch.object(frappe.db, "exists", side_effect=lambda doctype, name: name in existing):
			# "001" is the sequence, not an amendment: no record "IS-HR-POL" exists
			self.assertEqual(register.revision_number("IS-HR-POL-001"), 1)
			self.assertEqual(register.revision_number("IS-HR-POL-001-Rev.3"), 3)
			# a plain Frappe amendment of an existing record
			self.assertEqual(register.revision_number("IS-SHEQ-SP-001-1"), 2)
			self.assertEqual(register.base_document_number("IS-SHEQ-SP-001-1"), "IS-SHEQ-SP-001")
			self.assertEqual(register.revision_label("IS-HR-POL-001-Rev.3"), "3.0")
			self.assertEqual(register.base_document_number("IS-HR-POL-001-Rev.3"), "IS-HR-POL-001")
			self.assertEqual(register.base_document_number("IS-HR-POL-001"), "IS-HR-POL-001")

	def test_markdown_only_edit_drives_the_editor(self):
		doc = frappe.get_doc({"doctype": "Document Register", "document_markdown": "# Scope\n1. Applies to all.\n"})
		doc.sync_wording()
		self.assertEqual([line.kind for line in parse_wording(doc.document_wording)], ["heading", "clause"])

		doc = frappe.get_doc({"doctype": "Document Register", "document_markdown": "  \n"})
		doc.sync_wording()
		self.assertIsNone(doc.document_wording)
		self.assertIsNone(doc.document_markdown)

	def test_print_context(self):
		doc = frappe.get_doc(
			{
				"doctype": "Document Register",
				"name": "IS-HR-MCOP-001",
				"document_no": "IS-HR-MCOP-001",
				"document_name": "Disciplinary Code",
				"company": "Isambane Mining (Pty) Ltd",
				"effective_from": "2026-11-15",
				"revision_date": "2028-06-30",
				"document_wording": dump_delta(parse_markdown("# Preamble\n1. Text^[A note]\n")),
				"owners": [
					{"document_role": "Approver", "designation": "CEO", "employee_name": "A. Approver"},
					{"document_role": "Author", "designation": "Human Resources", "employee_name": "An Author"},
				],
			}
		)
		with (
			patch.object(register, "company_logo", return_value=None),
			patch.object(register.frappe, "get_all", return_value=[]),
			patch.object(register.frappe.db, "exists", return_value=False),
			patch.object(
				register.frappe.db,
				"get_value",
				side_effect=lambda doctype, *args, **kwargs: "Isambane Mining (Pty) Ltd"
				if doctype == "Company Abbreviation"
				else None,
			),
		):
			ctx = register.document_register_print_context(doc)
		self.assertEqual(ctx.title, "DISCIPLINARY CODE")
		self.assertEqual((ctx.revision, ctx.effective_date, ctx.effective_date_short), ("1.0", "15 November 2026", "15.11.2026"))
		# no distribution set -> the internal, confidential wording
		self.assertEqual(
			ctx.footer_lines,
			[
				"THIS DOCUMENT IS THE PROPERTY OF ISAMBANE MINING AND IS CONFIDENTIAL.",
				"IT MAY NOT BE COPIED OR DIVULGED TO 3RD PARTIES WITHOUT PERMISSION.",
			],
		)
		self.assertEqual([(a.role, a.title) for a in ctx.approvals], [("Originator", "Human Resources"), ("Approved by", "CEO")])
		self.assertEqual(len(ctx.history), register.MIN_HISTORY_ROWS)
		self.assertEqual((ctx.history[0].date, ctx.history[0].revision), ("15.11.2026", "1.0"))
		self.assertEqual(ctx.toc, [("1", "Preamble")])
		self.assertEqual(ctx.notes, ["A note"])

	def test_distribution_notice(self):
		self.assertEqual(
			" ".join(register.distribution_notice("Public", "Isambane Mining (Pty) Ltd")),
			"THIS DOCUMENT IS THE PROPERTY OF ISAMBANE MINING (PTY) LTD AND IS MADE PUBLICLY AVAILABLE "
			"IN TERMS OF SECTION 51 OF THE PROMOTION OF ACCESS TO INFORMATION ACT 2 OF 2000.",
		)
		self.assertEqual(
			" ".join(register.distribution_notice("Internal", "Excavo Mining (Pty) Ltd")),
			"THIS DOCUMENT IS THE PROPERTY OF EXCAVO MINING AND IS CONFIDENTIAL. "
			"IT MAY NOT BE COPIED OR DIVULGED TO 3RD PARTIES WITHOUT PERMISSION.",
		)

	def test_company_logo_never_borrows_another_companys(self):
		letter_heads = [
			frappe._dict(name="Isambane Mining", image="/files/is.png"),
			frappe._dict(name="Isambane", image="/files/short.png"),
		]
		with (
			patch.object(register.frappe.db, "get_value", return_value=None),
			patch.object(register.frappe, "get_all", return_value=letter_heads),
		):
			self.assertEqual(register.company_logo("Isambane Mining (Pty) Ltd"), "/files/is.png")
			self.assertIsNone(register.company_logo("Excavo Mining (Pty) Ltd"))


class UnitTestPdfHeader(UnitTestCase):
	def render(self, header_class):
		soup = BeautifulSoup(
			'<html><head><link rel="stylesheet" href="http://x/print.css"></head><body>'
			f'<div id="header-html"><div class="{header_class}">logo</div></div></body></html>',
			"html5lib",
		)
		content = soup.find(id="header-html").extract()
		return safety_pdf.pdf_header_html(
			soup=soup, head=soup.find("head").contents, content=content, styles=[], html_id="header-html", css="/*inline*/"
		)

	def test_document_register_header_inlines_css(self):
		html = self.render("drw-page-header")
		self.assertNotIn("print.css", html)
		self.assertIn("/*inline*/", html)

	def test_other_headers_unchanged(self):
		html = self.render("letter-head")
		self.assertIn("print.css", html)
		self.assertNotIn("/*inline*/", html)
