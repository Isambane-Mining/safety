# Copyright (c) 2026, BuFf0k and contributors
# For license information, please see license.txt

"""Document Register wording: storage, numbering, Markdown and print rendering.

Modelled on ir's Contract of Employment Template engine, trimmed to what a
controlled document (policy, code of practice, procedure ...) needs, plus
footnotes.

Storage
-------
The editor (safety/public/js/document_register_editor.bundle.js) stores the
wording in `document_wording` as a Quill Delta ({"ops": [...]}); the Markdown
tab (`document_markdown`) is the same content as Markdown, kept in step on
every save. Every line is one of:

- heading: a numbered section heading (1, 2, 3 ...)
- clause:  a numbered clause; its indent (0..MAX_INDENT) is its depth below
           the heading, so indent 0 -> 4.1, indent 1 -> 4.1.1, and so on
- bullet:  an unnumbered bullet point; never affects numbering
- text:    unnumbered wording; never affects numbering

Inline content is text (bold/italic/underline only), variables
({"drw-var": key}) filled from the Document Register record,
cross-references ({"drw-ref": {"anchor", "label"}}) that resolve to the
number of the heading/clause carrying that anchor, and footnotes
({"drw-note": "text"}) numbered in order of appearance.

Numbering rule (shared with the editor's CSS counters, keep them in step):
a heading increments the section number and clears every clause level; a
clause at indent k increments level k and clears every level below it;
bullet and text lines change nothing.
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass, field
from typing import Any

import frappe
from frappe import _
from frappe.utils import cint, getdate

MAX_INDENT = 8
INLINE_FORMATS = ("bold", "italic", "underline")
VAR_EMBED = "drw-var"
REF_EMBED = "drw-ref"
NOTE_EMBED = "drw-note"
ANCHOR_ATTR = "drw-anchor"


# ---- variables ----


@dataclass(frozen=True)
class WordingVariable:
	key: str
	label: str
	# text | long_date
	fmt: str = "text"
	description: str = ""


VARIABLES: tuple[WordingVariable, ...] = (
	WordingVariable("document_no", "Document Number", description="e.g. IS-HR-MCOP-001"),
	WordingVariable("document_name", "Document Name"),
	WordingVariable("company", "Company", description="Full company name, e.g. Isambane Mining (Pty) Ltd"),
	WordingVariable("department", "Department"),
	WordingVariable("document_class", "Document Class"),
	WordingVariable("document_subclass", "Document Subclass"),
	WordingVariable("revision_no", "Revision Number", description="e.g. 1.0, 2.0"),
	WordingVariable("effective_from", "Effective Date", fmt="long_date", description="e.g. 15 November 2026"),
	WordingVariable("revision_date", "Next Revision Date", fmt="long_date"),
)
VARIABLES_BY_KEY = {v.key: v for v in VARIABLES}


def long_date(value) -> str:
	"""'15 November 2026' - the controlled-document date style."""
	d = getdate(value)
	return f"{d.day} {d.strftime('%B %Y')}"


def variable_values(doc) -> dict[str, str]:
	"""Plain-text values for every variable, from a Document Register record."""
	from safety.safety.doctype.document_register.document_register import revision_label

	values = {}
	for var in VARIABLES:
		if var.key == "revision_no":
			raw = revision_label(doc.name or doc.document_no)
		else:
			raw = doc.get(var.key)
		if raw in (None, ""):
			values[var.key] = ""
		elif var.fmt == "long_date":
			values[var.key] = long_date(raw)
		else:
			values[var.key] = str(raw)
	return values


# ---- lines ----


@dataclass
class Segment:
	kind: str  # text | var | ref | note
	value: Any
	attrs: dict = field(default_factory=dict)


@dataclass
class Line:
	kind: str  # heading | clause | bullet | text
	indent: int = 0
	anchor: str | None = None
	segments: list[Segment] = field(default_factory=list)

	def is_blank(self) -> bool:
		return all(s.kind == "text" and not s.value.strip() for s in self.segments)


def load_delta(value) -> dict:
	if not value:
		return {"ops": []}
	if isinstance(value, str):
		try:
			value = json.loads(value)
		except ValueError:
			frappe.throw(_("Document Contents is not valid editor content."))
	if isinstance(value, list):
		value = {"ops": value}
	if not isinstance(value, dict) or not isinstance(value.get("ops"), list):
		frappe.throw(_("Document Contents is not valid editor content."))
	return value


def parse_wording(value) -> list[Line]:
	"""Delta -> lines, dropping every format and embed the editor doesn't support."""
	lines: list[Line] = []
	segments: list[Segment] = []

	for op in load_delta(value)["ops"]:
		if not isinstance(op, dict):
			continue
		insert = op.get("insert")
		attrs = op.get("attributes") or {}
		if isinstance(insert, str):
			inline = {k: True for k in INLINE_FORMATS if attrs.get(k)}
			parts = insert.split("\n")
			for i, part in enumerate(parts):
				if part:
					segments.append(Segment("text", clean_text(part), inline))
				if i < len(parts) - 1:
					lines.append(_make_line(attrs, segments))
					segments = []
		elif isinstance(insert, dict):
			if isinstance(insert.get(VAR_EMBED), str):
				segments.append(Segment("var", insert[VAR_EMBED]))
			elif isinstance(insert.get(REF_EMBED), dict):
				ref = insert[REF_EMBED]
				segments.append(
					Segment("ref", {"anchor": str(ref.get("anchor") or ""), "label": str(ref.get("label") or "")})
				)
			elif isinstance(insert.get(NOTE_EMBED), str):
				segments.append(Segment("note", clean_text(insert[NOTE_EMBED]).strip()))
	if segments:
		lines.append(_make_line({}, segments))
	return lines


def clean_text(text: str) -> str:
	return text.replace("\t", " ").replace("\u00a0", " ")


def _make_line(attrs: dict, segments: list[Segment]) -> Line:
	if attrs.get("header"):
		kind = "heading"
	elif attrs.get("list") == "ordered":
		kind = "clause"
	elif attrs.get("list") == "bullet":
		kind = "bullet"
	else:
		kind = "text"
	indent = 0 if kind == "heading" else max(0, min(cint(attrs.get("indent")), MAX_INDENT))
	return Line(kind, indent, str(attrs[ANCHOR_ATTR]) if attrs.get(ANCHOR_ATTR) else None, segments)


def to_delta(lines: list[Line]) -> dict:
	"""Lines -> the canonical Delta the editor loads. Duplicate anchors keep their first line."""
	ops: list[dict] = []
	seen_anchors: set[str] = set()
	for line in lines:
		for seg in line.segments:
			if seg.kind == "text":
				op = {"insert": seg.value}
				if seg.attrs:
					op["attributes"] = dict(seg.attrs)
				ops.append(op)
			elif seg.kind == "var":
				ops.append({"insert": {VAR_EMBED: seg.value}})
			elif seg.kind == "ref":
				ops.append({"insert": {REF_EMBED: dict(seg.value)}})
			elif seg.kind == "note":
				ops.append({"insert": {NOTE_EMBED: seg.value}})
		attrs: dict = {}
		if line.kind == "heading":
			attrs["header"] = 1
		elif line.kind == "clause":
			attrs["list"] = "ordered"
		elif line.kind == "bullet":
			attrs["list"] = "bullet"
		if line.indent and line.kind != "heading":
			attrs["indent"] = line.indent
		if line.anchor and line.anchor not in seen_anchors:
			attrs[ANCHOR_ATTR] = line.anchor
			seen_anchors.add(line.anchor)
		op = {"insert": "\n"}
		if attrs:
			op["attributes"] = attrs
		ops.append(op)
	return {"ops": ops}


def dump_delta(lines: list[Line]) -> str:
	return json.dumps(to_delta(lines), ensure_ascii=False, separators=(",", ":"))


def has_content(lines: list[Line]) -> bool:
	return any(not line.is_blank() for line in lines)


def number_lines(lines: list[Line]) -> list[str | None]:
	numbers: list[str | None] = []
	section = 0
	levels: list[int] = []
	for line in lines:
		if line.kind == "heading":
			section += 1
			levels = []
			numbers.append(str(section))
		elif line.kind == "clause":
			k = line.indent
			levels = (levels + [0] * (k + 1))[: k + 1]
			levels[k] += 1
			numbers.append(".".join(str(n) for n in (section, *levels)))
		else:
			numbers.append(None)
	return numbers


def validate_lines(lines: list[Line], for_submit: bool = False) -> list[str]:
	"""Human-readable problems. Structural ones always block a save; the
	drafting ones (empty or orphan clauses) only block submit."""
	errors: list[str] = []
	numbers = number_lines(lines)
	anchored = {line.anchor: (line, number) for line, number in zip(lines, numbers) if line.anchor}
	seen_heading = False

	for line, number in zip(lines, numbers):
		where = _("line {0}").format(number) if number else _("an unnumbered line")
		for seg in line.segments:
			if seg.kind == "var" and seg.value not in VARIABLES_BY_KEY:
				errors.append(_("Unknown variable {0} on {1}.").format(frappe.bold(seg.value), where))
			elif seg.kind == "ref":
				target = anchored.get(seg.value["anchor"])
				if not target:
					errors.append(
						_("The reference to {0} on {1} points to a heading or clause that no longer exists.").format(
							frappe.bold(seg.value["label"] or "?"), where
						)
					)
				elif not target[1]:
					errors.append(
						_("The reference to {0} on {1} points to unnumbered text.").format(
							frappe.bold(seg.value["label"] or "?"), where
						)
					)
			elif seg.kind == "note" and for_submit and not seg.value:
				errors.append(_("A footnote on {0} is empty.").format(where))

		if line.kind == "heading":
			seen_heading = True
		if for_submit and line.kind in ("heading", "clause"):
			if line.is_blank():
				errors.append(_("Numbered line {0} is empty.").format(number))
			if line.kind == "clause" and not seen_heading:
				errors.append(_("Clause {0} comes before the first Heading.").format(number))
	return errors


# ---- print rendering ----


@dataclass
class RenderedWording:
	body: str = ""
	toc: list[tuple[str, str]] = field(default_factory=list)  # (number, heading text)
	notes: list[str] = field(default_factory=list)  # footnote HTML, numbered from 1


def render_wording(lines: list[Line], values: dict[str, str] | None = None) -> RenderedWording:
	"""Lines -> the number | wording table the Document Register print format
	shows, plus its table of contents and footnotes.

	A table rather than hanging-indent paragraphs because wkhtmltopdf keeps a
	single <tr> together across a page break but ignores page-break-after on
	headings; each heading is merged with the row after it (one nested table
	in one outer row) so a heading never sits alone at the bottom of a page.
	Same approach as ir's render_contract()."""
	values = values or {}
	numbers = number_lines(lines)
	anchors = {line.anchor: number for line, number in zip(lines, numbers) if line.anchor and number}
	out = RenderedWording()

	entries: list[tuple[str, str]] = []  # (row html, kind)
	seen_heading = False
	for line, number in zip(lines, numbers):
		if line.kind != "heading" and line.is_blank():
			continue
		content = "".join(_render_segment(seg, values, anchors, out.notes) for seg in line.segments)
		if line.kind == "heading":
			seen_heading = True
			out.toc.append((number, _plain_text(line, values)))
			entries.append(
				(
					f'<tr class="drw-heading"><td class="drw-num">{number}.</td><td class="drw-text">{content}</td></tr>',
					"heading",
				)
			)
		elif line.kind == "clause":
			entries.append(
				(f'<tr class="drw-clause"><td class="drw-num">{number}</td><td class="drw-text">{content}</td></tr>', "clause")
			)
		elif line.kind == "bullet":
			pad = f"{1.4 + line.indent * 1.4:.1f}em"
			entries.append(
				(
					'<tr class="drw-bullet"><td class="drw-num"></td><td class="drw-text">'
					f'<div style="padding-left:{pad};text-indent:-1.4em;">&bull;&nbsp;&nbsp;{content}</div></td></tr>',
					"bullet",
				)
			)
		elif seen_heading:
			pad = f' style="padding-left:{line.indent * 1.4:.1f}em;"' if line.indent else ""
			entries.append(
				(f'<tr class="drw-para"><td class="drw-num"></td><td class="drw-text"{pad}>{content}</td></tr>', "text")
			)
		else:
			entries.append((f'<tr class="drw-para"><td class="drw-text" colspan="2">{content}</td></tr>', "text"))

	rows = []
	i = 0
	while i < len(entries):
		row, kind = entries[i]
		if kind == "heading" and i + 1 < len(entries) and entries[i + 1][1] != "heading":
			rows.append(
				'<tr class="drw-keep"><td colspan="2"><table class="drw-table">'
				f"{_COLGROUP}<tbody>{row}{entries[i + 1][0]}</tbody></table></td></tr>"
			)
			i += 2
			continue
		rows.append(row)
		i += 1

	if rows:
		out.body = f'<table class="drw-table drw-body">{_COLGROUP}<tbody>{"".join(rows)}</tbody></table>'
	return out


_COLGROUP = '<colgroup><col class="drw-num-col"><col></colgroup>'


def _render_segment(seg: Segment, values: dict[str, str], anchors: dict[str, str], notes: list[str]) -> str:
	if seg.kind == "var":
		return html.escape(values.get(seg.value) or "")
	if seg.kind == "ref":
		return html.escape(anchors.get(seg.value["anchor"], "??"))
	if seg.kind == "note":
		if not seg.value:
			return ""
		notes.append(html.escape(seg.value))
		return f'<sup class="drw-fn">{len(notes)}</sup>'
	out = html.escape(seg.value)
	if seg.attrs.get("bold"):
		out = f"<b>{out}</b>"
	if seg.attrs.get("italic"):
		out = f"<i>{out}</i>"
	if seg.attrs.get("underline"):
		out = f"<u>{out}</u>"
	return out


def _plain_text(line: Line, values: dict[str, str]) -> str:
	parts = []
	for seg in line.segments:
		if seg.kind == "text":
			parts.append(seg.value)
		elif seg.kind == "var":
			parts.append(values.get(seg.value) or "")
	return re.sub(r"\s+", " ", "".join(parts)).strip()


# ---- Markdown (the power-user tab) ----
#
#   # Preamble {#preamble}
#   1. The primary aim of discipline is ...
#       1. Constitution of the Republic of South Africa, 1996;^[Act No 108 of 1996.]
#   1. See paragraph [Preamble](#preamble).
#   - A bullet point
#   Unnumbered text (indent with 4 spaces per level)
#
# Inline: **bold**, *italic*, <u>underline</u>, {{variable}}, [label](#anchor),
# ^[footnote text]. A trailing {#anchor} block names the line for references.
# Escape a literal * { [ < ^ or \ with a backslash.

MD_INDENT = "    "
_MD_ESCAPE = re.compile(r"([\\*{\[<^])")
_MD_ATTRS = re.compile(r"\s*\{#([\w-]+)\}\s*$")
_MD_INLINE = re.compile(
	r"\\(?P<esc>.)|(?P<bold>\*\*)|(?P<italic>\*)|(?P<u_open><u>)|(?P<u_close></u>)"
	r"|\{\{\s*(?P<var>[\w:.-]+)\s*\}\}|\[(?P<ref_label>(?:\\.|[^\]\\])*)\]\(#(?P<ref_anchor>[\w-]+)\)"
	r"|\^\[(?P<note>(?:\\.|[^\]\\])*)\]"
)


def to_markdown(lines: list[Line]) -> str:
	out = []
	for line in lines:
		if line.kind == "heading":
			prefix = "# "
		elif line.kind == "clause":
			prefix = MD_INDENT * line.indent + "1. "
		elif line.kind == "bullet":
			prefix = MD_INDENT * line.indent + "- "
		else:
			prefix = MD_INDENT * line.indent
		text = _segments_to_markdown(line.segments)
		if line.kind == "text":
			# A text line that happens to start like a heading/clause/bullet.
			text = re.sub(
				r"^(#)(?= )|^(\d+)\.(?=\s)|^(-)(?= )",
				lambda m: "\\#" if m.group(1) else "\\-" if m.group(3) else m.group(2) + "\\.",
				text,
			)
		suffix = f" {{#{line.anchor}}}" if line.anchor else ""
		if line.kind == "text" and not text and not suffix:
			out.append("")
		else:
			out.append(f"{prefix}{text}{suffix}")
	return "\n".join(out).rstrip("\n") + "\n"


def _segments_to_markdown(segments: list[Segment]) -> str:
	out = []
	state = {"bold": False, "italic": False, "underline": False}
	markers = {"bold": ("**", "**"), "italic": ("*", "*"), "underline": ("<u>", "</u>")}

	def set_state(wanted: dict):
		# close inner-most first, then open
		for fmt in ("underline", "italic", "bold"):
			if state[fmt] and not wanted.get(fmt):
				out.append(markers[fmt][1])
				state[fmt] = False
		for fmt in ("bold", "italic", "underline"):
			if wanted.get(fmt) and not state[fmt]:
				out.append(markers[fmt][0])
				state[fmt] = True

	for seg in segments:
		if seg.kind == "text":
			set_state(seg.attrs)
			out.append(_MD_ESCAPE.sub(r"\\\1", seg.value))
		else:
			set_state({})
			if seg.kind == "var":
				out.append("{{" + seg.value + "}}")
			elif seg.kind == "ref":
				label = re.sub(r"([\\\]\[])", r"\\\1", seg.value["label"])
				out.append(f"[{label}](#{seg.value['anchor']})")
			elif seg.kind == "note":
				out.append("^[" + re.sub(r"([\\\]])", r"\\\1", seg.value) + "]")
	set_state({})
	return "".join(out).rstrip()


def parse_markdown(text: str) -> list[Line]:
	lines: list[Line] = []
	for raw in (text or "").replace("\r\n", "\n").split("\n"):
		raw = raw.replace("\t", MD_INDENT).rstrip()
		anchor = None
		match = _MD_ATTRS.search(raw)
		if match and not raw[: match.start()].endswith("\\"):
			anchor = match.group(1)
			raw = raw[: match.start()]

		stripped = raw.lstrip(" ")
		indent = min((len(raw) - len(stripped)) // len(MD_INDENT), MAX_INDENT)
		if stripped.startswith("# "):
			kind, body, indent = "heading", stripped[2:], 0
		elif m := re.match(r"\d+\.\s+", stripped):
			kind, body = "clause", stripped[m.end() :]
		elif m := re.match(r"[-*]\s+", stripped):
			kind, body = "bullet", stripped[m.end() :]
		else:
			kind, body = "text", stripped
		lines.append(Line(kind, indent, anchor, _parse_inline(body)))
	while lines and lines[-1].kind == "text" and not lines[-1].segments:
		lines.pop()
	return lines


def _parse_inline(body: str) -> list[Segment]:
	segments: list[Segment] = []
	state = {"bold": False, "italic": False, "underline": False}
	buffer: list[str] = []

	def flush():
		if buffer:
			segments.append(Segment("text", clean_text("".join(buffer)), {k: True for k, v in state.items() if v}))
			buffer.clear()

	pos = 0
	for m in _MD_INLINE.finditer(body):
		buffer.append(body[pos : m.start()])
		pos = m.end()
		if m.group("esc") is not None:
			buffer.append(m.group("esc"))
			continue
		flush()
		if m.group("bold"):
			state["bold"] = not state["bold"]
		elif m.group("italic"):
			state["italic"] = not state["italic"]
		elif m.group("u_open"):
			state["underline"] = True
		elif m.group("u_close"):
			state["underline"] = False
		elif m.group("var"):
			segments.append(Segment("var", m.group("var")))
		elif m.group("ref_anchor"):
			label = re.sub(r"\\(.)", r"\1", m.group("ref_label"))
			segments.append(Segment("ref", {"anchor": m.group("ref_anchor"), "label": label}))
		else:
			segments.append(Segment("note", clean_text(re.sub(r"\\(.)", r"\1", m.group("note"))).strip()))
	buffer.append(body[pos:])
	flush()
	return [s for s in segments if s.kind != "text" or s.value]


# ---- legacy HTML import (the old Text Editor `contents` field) ----

_SUPERSCRIPT_DIGITS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
_SUPERSCRIPT_RUN = re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹]+")
_LEADING_NUMBER = re.compile(r"^\s*(\d+(?:\.\d+)*)\.?\s+(?=\S)")
_FOOTNOTE_HEADING = re.compile(r"^\s*(\d+\.?\s*)?(foot\s*notes?|end\s*notes?)\s*$", re.I)


def lines_from_html(source: str) -> list[Line]:
	"""Best-effort conversion of the pasted Word / Text Editor HTML the old
	`contents` field held into lines.

	- everything before the first heading (pasted cover tables, table of
	  contents, blank lines) is dropped - the print format now generates it;
	- h1-h3 become headings, manual numbers ("1. PREAMBLE") stripped;
	- ordered list items and paragraphs starting "1.2." become clauses at the
	  depth their number (or list indent) implies, numbers stripped;
	- bullet list items become bullets, everything else text;
	- Word footnotes ([1] links / superscript digits, with their definitions
	  at the end or under a "Footnotes" heading) become real footnotes.
	"""
	from bs4 import BeautifulSoup, NavigableString, Tag

	soup = BeautifulSoup(source or "", "html.parser")
	root = soup.find(class_="ql-editor") or soup

	blocks: list[tuple[str, int, Tag]] = []  # (kind, indent, tag)
	for el in root.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "p", "li"]):
		if el.find_parent(["table", "li"]) or (el.name == "p" and el.find_parent(["h1", "h2", "h3", "li"])):
			continue
		if el.name in ("h1", "h2", "h3"):
			blocks.append(("heading", 0, el))
		elif el.name == "li":
			kind = "bullet" if el.get("data-list") == "bullet" or el.find_parent("ul") else "clause"
			blocks.append((kind, _ql_indent(el), el))
		else:
			blocks.append(("text", _ql_indent(el), el))

	first_heading = next((i for i, b in enumerate(blocks) if b[0] == "heading"), None)
	if first_heading:
		blocks = blocks[first_heading:]

	# Footnote definitions: "[n] text" paragraphs, or "¹ text" paragraphs under
	# a Footnotes heading (which is dropped with them).
	definitions: dict[str, Tag] = {}
	kept: list[tuple[str, int, Tag]] = []
	in_notes = False
	for kind, indent, el in blocks:
		text = el.get_text(" ", strip=True)
		if kind == "heading":
			in_notes = bool(_FOOTNOTE_HEADING.match(text))
			if in_notes:
				continue
		key = _footnote_definition_key(el, in_notes)
		if key and key not in definitions:
			definitions[key] = el
			continue
		kept.append((kind, indent, el))

	lines: list[Line] = []
	section_clause_indents: list[int] = []
	section_start = 0
	for kind, indent, el in kept:
		segments = _html_segments(el, definitions, NavigableString, Tag)
		text = "".join(s.value for s in segments if s.kind == "text")
		number = _LEADING_NUMBER.match(text)
		if kind == "heading":
			_normalise_indents(lines, section_start, section_clause_indents)
			section_start, section_clause_indents = len(lines), []
			if number:
				segments = _strip_leading(segments, number.end())
			lines.append(Line("heading", 0, None, segments))
			continue
		if not segments or all(s.kind == "text" and not s.value.strip() for s in segments):
			continue
		if kind == "text" and number and "." in number.group(1):
			kind, indent = "clause", number.group(1).count(".") - 1
			segments = _strip_leading(segments, number.end())
			lines.append(Line(kind, min(indent, MAX_INDENT), None, segments))
			continue
		if kind == "clause":
			section_clause_indents.append(len(lines))
		lines.append(Line(kind, min(indent, MAX_INDENT), None, _strip_leading(segments, 0)))
	_normalise_indents(lines, section_start, section_clause_indents)
	return lines


def _ql_indent(el) -> int:
	for cls in el.get("class") or []:
		if m := re.fullmatch(r"ql-indent-(\d+)", cls):
			return int(m.group(1))
	return 0


def _normalise_indents(lines: list[Line], start: int, clause_rows: list[int]):
	"""List items under one heading start at their section's shallowest indent."""
	if not clause_rows:
		return
	offset = min(lines[i].indent for i in clause_rows)
	if not offset:
		return
	for line in lines[start:]:
		if line.kind in ("clause", "bullet", "text"):
			line.indent = max(0, line.indent - offset)


def _footnote_definition_key(el, in_notes: bool) -> str | None:
	anchor = el.find("a", href=re.compile(r"#_ftnref\d+"))
	if anchor:
		return re.search(r"\d+", anchor["href"]).group(0)
	if in_notes:
		text = el.get_text("", strip=True)
		if m := re.match(r"^(?:\[(\d+)\]|([⁰¹²³⁴⁵⁶⁷⁸⁹]+)|(\d+)[.)]?\s)", text):
			return m.group(1) or (m.group(2) or "").translate(_SUPERSCRIPT_DIGITS) or m.group(3)
	return None


def _footnote_text(el) -> str:
	text = el.get_text("", strip=False)
	text = re.sub(r"^\s*(?:\[\d+\]|[⁰¹²³⁴⁵⁶⁷⁸⁹]+|\d+[.)]?)\s*", "", clean_text(text))
	return re.sub(r"\s+", " ", text).strip()


def _html_segments(el, definitions, NavigableString, Tag) -> list[Segment]:
	segments: list[Segment] = []

	def note(key: str, fallback: str):
		definition = definitions.get(key)
		if definition is not None:
			segments.append(Segment("note", _footnote_text(definition)))
		else:
			segments.append(Segment("text", fallback, {}))

	def walk(node, fmt: dict):
		for child in node.children:
			if isinstance(child, NavigableString):
				text = clean_text(str(child))
				if not text:
					continue
				pos = 0
				for m in _SUPERSCRIPT_RUN.finditer(text):
					key = m.group(0).translate(_SUPERSCRIPT_DIGITS)
					if key in definitions:
						segments.append(Segment("text", text[pos : m.start()], dict(fmt)))
						note(key, m.group(0))
						pos = m.end()
				segments.append(Segment("text", text[pos:], dict(fmt)))
			elif isinstance(child, Tag):
				if "ql-ui" in (child.get("class") or []):
					continue
				if child.name == "br":
					segments.append(Segment("text", " ", dict(fmt)))
					continue
				if child.name == "a" and (m := re.fullmatch(r"#_ftn(\d+)", child.get("href") or "")):
					note(m.group(1), child.get_text())
					continue
				if child.name == "sup" and (key := child.get_text(strip=True).strip("[]")) in definitions:
					note(key, child.get_text())
					continue
				inner = dict(fmt)
				if child.name in ("b", "strong"):
					inner["bold"] = True
				elif child.name in ("i", "em"):
					inner["italic"] = True
				elif child.name == "u":
					inner["underline"] = True
				walk(child, inner)

	walk(el, {})
	# merge neighbours with the same formatting, collapse whitespace
	merged: list[Segment] = []
	for seg in segments:
		if seg.kind == "text":
			seg.value = re.sub(r"\s+", " ", seg.value)
			if not seg.value:
				continue
			if merged and merged[-1].kind == "text" and merged[-1].attrs == seg.attrs:
				merged[-1].value += seg.value
				continue
		merged.append(seg)
	return merged


def _strip_leading(segments: list[Segment], count: int) -> list[Segment]:
	"""Drop the first `count` characters of text (a manual number) and any
	leading/trailing whitespace."""
	out = [Segment(s.kind, s.value, dict(s.attrs)) for s in segments]
	remaining = count
	while out and out[0].kind == "text" and (remaining or not out[0].value.strip()):
		first = out[0]
		cut = min(remaining, len(first.value))
		first.value = first.value[cut:]
		remaining -= cut
		if remaining == 0:
			first.value = first.value.lstrip()
		if not first.value:
			out.pop(0)
		elif not remaining:
			break
	if out and out[-1].kind == "text":
		out[-1].value = out[-1].value.rstrip()
		if not out[-1].value:
			out.pop()
	return out
