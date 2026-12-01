# Copyright (c) 2026, BuFf0k and contributors
# For license information, please see license.txt

"""wkhtmltopdf repeating-header fix for the Document Register print format.

Frappe renders a print format's #header-html as its own small document per
page, carrying the main page's <head>: <link>/<script> tags wkhtmltopdf
fetches over HTTP once for every page. That load races the page render, and
the header's logo then only lands on some pages (confirmed on the lab: 5 of
19 pages). Frappe already avoids this for #footer-html by inlining the print
CSS instead of linking it; this renders the Document Register header the
same way.

Every other print format goes through Frappe's own pdf_header_html unchanged.
"""

from frappe.utils.pdf import pdf_header_html as frappe_pdf_header_html

DOCUMENT_REGISTER_HEADER_CLASS = "drw-page-header"


def pdf_header_html(soup, head, content, styles, html_id, css, path=None):
	if html_id == "header-html" and content.find(class_=DOCUMENT_REGISTER_HEADER_CLASS):
		# html_id="footer-html" selects the template's inline-CSS branch.
		return frappe_pdf_header_html(
			soup=soup, head=head, content=content, styles=styles, html_id="footer-html", css=css, path=path
		)
	return frappe_pdf_header_html(
		soup=soup, head=head, content=content, styles=styles, html_id=html_id, css=css, path=path
	)
