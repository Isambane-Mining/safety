# Copyright (c) 2026, BuFf0k and contributors
# For license information, please see license.txt

import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, get_url, nowdate

from safety.safety.doctype.document_register import document_wording as wording


REVISION_PATTERN = re.compile(r"^(?P<base>.+)-Rev\.(?P<revision>\d+)$")
FRAPPE_AMENDMENT_PATTERN = re.compile(r"^(?P<base>.+)-(?P<amendment>\d+)$")


class DocumentRegister(Document):
	def before_naming(self):
		self.set_document_number()

	def autoname(self):
		self.set_document_number()

	def before_insert(self):
		self.set_document_number()

	def validate(self):
		if self.name:
			self.document_no = self.name
		self.sync_wording()

	def before_submit(self):
		if not self.attach:
			frappe.throw(_("You cannot submit this document unless 'Attach Executed Document' is populated."))
		lines = wording.parse_wording(self.document_wording)
		if wording.has_content(lines):
			self.raise_for(wording.validate_lines(lines, for_submit=True))

	# ------------------------------------------------------------------
	# DOCUMENT CONTENTS (editor + Markdown tab)
	# ------------------------------------------------------------------
	def sync_wording(self):
		"""Store only what the editor can produce and keep the Markdown tab in step."""
		lines = self.wording_lines_from_input()
		self.raise_for(wording.validate_lines(lines))
		if wording.has_content(lines):
			self.document_wording = wording.dump_delta(lines)
			self.document_markdown = wording.to_markdown(lines)
		else:
			self.document_wording = None
			self.document_markdown = None

	def wording_lines_from_input(self):
		"""The editor wins, unless only the Markdown tab was edited."""
		markdown_edited = self.has_value_changed("document_markdown") and (self.document_markdown or "").strip()
		wording_edited = (
			self.has_value_changed("document_wording") and wording.load_delta(self.document_wording)["ops"]
		)
		if markdown_edited and not wording_edited:
			return wording.parse_markdown(self.document_markdown)
		return wording.parse_wording(self.document_wording)

	@staticmethod
	def raise_for(errors):
		if errors:
			frappe.throw("<br>".join(errors), title=_("Document Contents"))

	def set_document_number(self):
		if self.amended_from:
			self.set_revision_document_number()
		else:
			self.set_original_document_number()

	def set_original_document_number(self):
		company_abbrev = self.get_company_abbrev()
		department_abbrev = self.get_department_abbrev()
		subclass_abbrev = self.get_subclass_abbrev()

		prefix = f"{company_abbrev}-{department_abbrev}-{subclass_abbrev}"
		next_number = self.get_next_number(prefix)

		document_no = f"{prefix}-{next_number}"

		self.name = document_no
		self.document_no = document_no

	def set_revision_document_number(self):
		base_document_no = self.get_base_document_no(self.amended_from)
		next_revision = self.get_next_revision_number(base_document_no)

		document_no = f"{base_document_no}-Rev.{next_revision}"

		self.name = document_no
		self.document_no = document_no

	def get_base_document_no(self, document_no):
		if not document_no:
			frappe.throw(_("Amended From is required to create a revision."))

		revision_match = REVISION_PATTERN.match(document_no)
		if revision_match:
			return revision_match.group("base")

		frappe_amendment_match = FRAPPE_AMENDMENT_PATTERN.match(document_no)
		if frappe_amendment_match:
			possible_base = frappe_amendment_match.group("base")

			if frappe.db.exists("Document Register", possible_base):
				return possible_base

		return document_no

	def get_next_revision_number(self, base_document_no):
		"""
		The original submitted document is treated as Rev.1.

		Examples:
		    IS-HR-POL-001          = original / Rev.1
		    IS-HR-POL-001-Rev.2    = first amendment
		    IS-HR-POL-001-Rev.3    = second amendment

		Cancelled revisions are included because a cancelled Rev.2 must still
		cause the next amended document to become Rev.3.
		"""

		existing = frappe.db.sql(
			"""
			SELECT name
			FROM `tabDocument Register`
			WHERE name = %s
			   OR name LIKE %s
			   OR name LIKE %s
			""",
			(
				base_document_no,
				f"{base_document_no}-Rev.%",
				f"{base_document_no}-%",
			),
			as_dict=True,
		)

		max_revision = 1

		for row in existing:
			name = row.name or ""

			if name == base_document_no:
				max_revision = max(max_revision, 1)
				continue

			revision_match = REVISION_PATTERN.match(name)
			if revision_match and revision_match.group("base") == base_document_no:
				max_revision = max(max_revision, int(revision_match.group("revision")))
				continue

			# This handles documents already created as Frappe amendments,
			# e.g. IS-HR-POL-001-1. Treat the first Frappe amendment as Rev.2,
			# the second as Rev.3, etc.
			frappe_amendment_match = FRAPPE_AMENDMENT_PATTERN.match(name)
			if frappe_amendment_match and frappe_amendment_match.group("base") == base_document_no:
				amendment_number = int(frappe_amendment_match.group("amendment"))
				max_revision = max(max_revision, amendment_number + 1)

		return max_revision + 1

	def get_company_abbrev(self):
		if not self.company:
			frappe.throw(_("Company is required."))

		company_abbrev = frappe.db.get_value(
			"Company Abbreviation",
			self.company,
			"company_abbrev",
		)

		if not company_abbrev:
			frappe.throw(_("Company Abbreviation is missing for company {0}.").format(self.company))

		return company_abbrev.strip()

	def get_department_abbrev(self):
		if not self.department:
			frappe.throw(_("Department is required."))

		return self.department.strip()

	def get_subclass_abbrev(self):
		if not self.document_subclass:
			frappe.throw(_("Document Subclass is required."))

		subclass_abbrev = frappe.db.get_value(
			"Document Register Subclass",
			self.document_subclass,
			"subclass_abbrev",
		)

		if not subclass_abbrev:
			frappe.throw(_("Subclass Abbreviation is missing for subclass {0}.").format(self.document_subclass))

		return subclass_abbrev.strip()

	def get_next_number(self, prefix):
		like_pattern = f"{prefix}-%"

		existing = frappe.db.sql(
			"""
			SELECT name
			FROM `tabDocument Register`
			WHERE name LIKE %s
			ORDER BY creation DESC
			""",
			(like_pattern,),
			as_dict=True,
		)

		max_number = 0

		for row in existing:
			name = row.name or ""

			if REVISION_PATTERN.match(name):
				continue

			parts = name.split("-")

			if len(parts) < 4:
				continue

			last_part = parts[-1]

			if last_part.isdigit():
				max_number = max(max_number, int(last_part))

		return str(max_number + 1).zfill(3)


# ------------------------------------------------------------------
# REVISIONS
# ------------------------------------------------------------------
def revision_number(document_no):
	"""IS-HR-POL-001 -> 1, IS-HR-POL-001-Rev.3 -> 3, IS-HR-POL-001-1 (a plain
	Frappe amendment, before Rev. naming) -> 2."""
	document_no = document_no or ""
	if match := REVISION_PATTERN.match(document_no):
		return int(match.group("revision"))
	if (match := FRAPPE_AMENDMENT_PATTERN.match(document_no)) and frappe.db.exists(
		"Document Register", match.group("base")
	):
		return int(match.group("amendment")) + 1
	return 1


def revision_label(document_no):
	"""The controlled-document revision style: 1.0, 2.0 ..."""
	return f"{revision_number(document_no)}.0"


def base_document_number(document_no):
	document_no = document_no or ""
	if match := REVISION_PATTERN.match(document_no):
		return match.group("base")
	if (match := FRAPPE_AMENDMENT_PATTERN.match(document_no)) and frappe.db.exists(
		"Document Register", match.group("base")
	):
		return match.group("base")
	return document_no


def get_revision_history(doc):
	"""Every issued revision of this document up to and including `doc`,
	oldest first: the original, then each Rev.N / Frappe amendment. Drafts
	other than `doc` itself never count; cancelled ones do, because amending
	cancels the revision it replaces."""
	base = base_document_number(doc.name)
	current = revision_number(doc.name)
	rows = frappe.get_all(
		"Document Register",
		filters=[["name", "like", f"{base}%"]],
		fields=["name", "docstatus", "effective_from", "change_summary"],
	)
	history = []
	for row in rows:
		if row.name == doc.name or row.docstatus == 0:
			continue
		if base_document_number(row.name) != base:
			continue
		number = revision_number(row.name)
		if number < current:
			history.append((number, row))
	history.append((current, doc))
	history.sort(key=lambda item: item[0])
	return [
		frappe._dict(
			revision=f"{number}.0",
			date=frappe.utils.getdate(row.effective_from).strftime("%d.%m.%Y") if row.effective_from else "",
			changes=row.change_summary or (_("Initial issue") if number == 1 else ""),
		)
		for number, row in history
	]


# ------------------------------------------------------------------
# PRINT FORMAT
# ------------------------------------------------------------------
APPROVAL_ROLES = {"Author": "Originator", "Approver": "Approved by"}
MIN_HISTORY_ROWS = 4


def document_register_print_context(doc):
	"""Everything the Document Register print format needs, in one call
	(registered as a Jinja method in hooks.py)."""
	values = wording.variable_values(doc)
	rendered = wording.render_wording(wording.parse_wording(doc.document_wording), values)

	base = base_document_number(doc.name)
	first_effective = doc.effective_from
	if base != doc.name:
		first_effective = frappe.db.get_value("Document Register", base, "effective_from") or first_effective

	approvals = [
		frappe._dict(
			role=_(APPROVAL_ROLES.get(row.document_role, row.document_role or "")),
			title=row.designation or "",
			name=row.employee_name or "",
		)
		for row in sorted(doc.get("owners") or [], key=lambda r: (r.document_role != "Author", r.idx))
	]

	history = get_revision_history(doc)
	history += [frappe._dict(revision="", date="", changes="")] * max(0, MIN_HISTORY_ROWS - len(history))

	company_name = frappe.db.get_value("Company Abbreviation", doc.company, "company") or doc.company

	return frappe._dict(
		title=(doc.document_name or "").upper(),
		document_no=doc.document_no or doc.name,
		revision=revision_label(doc.name),
		effective_date=wording.long_date(doc.effective_from) if doc.effective_from else "",
		effective_date_short=frappe.utils.getdate(doc.effective_from).strftime("%d.%m.%Y") if doc.effective_from else "",
		first_effective_date=wording.long_date(first_effective) if first_effective else "",
		revision_date=wording.long_date(doc.revision_date) if doc.revision_date else "",
		company=company_name,
		footer_lines=distribution_notice(doc.get("distribution"), company_name),
		logo=embedded_image(company_logo(company_name)),
		approvals=approvals,
		history=history,
		body=rendered.body,
		toc=rendered.toc,
		notes=rendered.notes,
	)


def distribution_notice(distribution, company):
	"""The footer's two lines of property/confidentiality wording.

	Internal documents name the company without its "(Pty) Ltd" suffix, as
	the source template does; public ones use the full registered name."""
	company = company or ""
	if distribution == "Public":
		return [
			f"THIS DOCUMENT IS THE PROPERTY OF {company.upper()} AND IS MADE PUBLICLY AVAILABLE",
			"IN TERMS OF SECTION 51 OF THE PROMOTION OF ACCESS TO INFORMATION ACT 2 OF 2000.",
		]
	short = re.sub(r"\s*\((?:pty|rf)\)\s*ltd\.?\s*$", "", company, flags=re.I).upper()
	return [
		f"THIS DOCUMENT IS THE PROPERTY OF {short} AND IS CONFIDENTIAL.",
		"IT MAY NOT BE COPIED OR DIVULGED TO 3RD PARTIES WITHOUT PERMISSION.",
	]


def company_logo(company):
	"""The Company's own logo, else the Letter Head named after it (e.g.
	"Isambane Mining" for Isambane Mining (Pty) Ltd). Never another
	company's logo: no match prints no logo."""
	if not company:
		return None
	logo = frappe.db.get_value("Company", company, "company_logo")
	if logo:
		return logo
	letter_heads = frappe.get_all(
		"Letter Head", filters={"disabled": 0, "image": ["is", "set"]}, fields=["name", "image"]
	)
	matches = [lh for lh in letter_heads if company.lower().startswith(lh.name.lower())]
	if matches:
		return max(matches, key=lambda lh: len(lh.name)).image
	return None


LOGO_MAX_WIDTH_MM = 62
LOGO_MAX_HEIGHT_MM = 20


def embedded_image(file_url):
	"""The logo as an inline data: URI with explicit dimensions.

	wkhtmltopdf renders the repeating header as a separate page load per
	page, and an <img> without a fixed size (or fetched by URL) only lands on
	some of them - it lays the header out before the image has a size.
	Returns {"src", "style"} or None."""
	if not file_url:
		return None
	import base64
	import io
	import mimetypes

	from PIL import Image

	try:
		content = frappe.get_doc("File", {"file_url": file_url}).get_content()
		if isinstance(content, str):
			content = content.encode()
		width, height = Image.open(io.BytesIO(content)).size
	except Exception:
		return None
	scale = min(LOGO_MAX_WIDTH_MM / width, LOGO_MAX_HEIGHT_MM / height)
	mime_type = mimetypes.guess_type(file_url)[0] or "image/png"
	return frappe._dict(
		src=f"data:{mime_type};base64,{base64.b64encode(content).decode()}",
		style=f"width:{width * scale:.1f}mm;height:{height * scale:.1f}mm;",
	)


# ------------------------------------------------------------------
# EDITOR ENDPOINTS
# ------------------------------------------------------------------
@frappe.whitelist()
def get_editor_config():
	frappe.has_permission("Document Register", "read", throw=True)
	return {
		"max_indent": wording.MAX_INDENT,
		"variables": [
			{"key": v.key, "label": v.label, "description": v.description} for v in wording.VARIABLES
		],
	}


@frappe.whitelist()
def wording_to_markdown(document_wording=None):
	frappe.has_permission("Document Register", "read", throw=True)
	return wording.to_markdown(wording.parse_wording(document_wording))


@frappe.whitelist()
def markdown_to_wording(document_markdown=None):
	"""Markdown tab -> editor content; problems come back as messages, not
	errors, so half-typed Markdown never interrupts the user."""
	frappe.has_permission("Document Register", "read", throw=True)
	lines = wording.parse_markdown(document_markdown or "")
	return {"document_wording": wording.dump_delta(lines), "errors": wording.validate_lines(lines)}


@frappe.whitelist()
def import_legacy_contents(name):
	"""Convert this draft's old Text Editor contents into the editor format
	(the form's "Import Legacy Contents" button)."""
	doc = frappe.get_doc("Document Register", name)
	doc.check_permission("write")
	if doc.docstatus != 0:
		frappe.throw(_("Only a draft can be changed."))
	lines = wording.lines_from_html(doc.contents)
	return wording.dump_delta(lines)


# ------------------------------------------------------------------
# AUTHOR REVISION REMINDERS
# ------------------------------------------------------------------
def send_author_revision_reminders():
	"""Scheduler entry point (daily). Emails every employee listed as an
	"Author" on a submitted Document Register's Owners table, once, when the
	document's Next Revision Date falls within the configured lead window
	(Safety Settings > Document Register Reminder, default 30 days).

	Each document is only marked as reminded once an email has actually gone
	out, so a document with no resolvable Author email is retried on later
	daily runs until it either gets one or its revision date passes.
	"""
	days_before = frappe.db.get_single_value(
		"Safety Settings", "document_register_reminder_days_before"
	) or 30

	today = nowdate()
	window_end = add_days(today, days_before)

	names = frappe.get_all(
		"Document Register",
		filters={
			"docstatus": 1,
			"author_reminder_sent": 0,
			"revision_date": ["between", [today, window_end]],
		},
		pluck="name",
	)

	for name in names:
		_send_author_reminder_for_document(name)


def _send_author_reminder_for_document(name):
	doc = frappe.get_doc("Document Register", name)

	authors = [row for row in doc.owners if row.document_role == "Author" and row.employee]
	if not authors:
		return

	register_url = get_url(f"/app/document-register/{doc.name}")
	sent_any = False

	for row in authors:
		email = _get_employee_email(row.employee)
		if not email:
			continue

		message = "<br>".join([
			f"Dear {frappe.utils.escape_html(row.employee_name or '')},",
			"",
			(
				f"The document \"{frappe.utils.escape_html(doc.document_name or '')}\" "
				f"({frappe.utils.escape_html(doc.document_no or doc.name)}) is due for revision on "
				f"{frappe.utils.escape_html(str(doc.revision_date or ''))}."
			),
			"",
			f'<a href="{register_url}">View Document Register</a>',
		])

		frappe.sendmail(
			recipients=[email],
			subject=f"Document Revision Due: {doc.document_no or doc.name}",
			message=message,
		)
		sent_any = True

	if sent_any:
		frappe.db.set_value("Document Register", doc.name, "author_reminder_sent", 1)


def _get_employee_email(employee):
	emp = frappe.db.get_value(
		"Employee",
		employee,
		["user_id", "prefered_email", "company_email", "personal_email"],
		as_dict=True,
	)
	if not emp:
		return None

	if emp.user_id:
		user_email = frappe.db.get_value("User", emp.user_id, "email")
		if user_email:
			return user_email

	return emp.prefered_email or emp.company_email or emp.personal_email