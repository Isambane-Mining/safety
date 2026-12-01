// Copyright (c) 2026, BuFf0k and contributors
// For license information, please see license.txt

// Document Register contents editor.
//
// A deliberately small Quill instance, modelled on ir's Contract of
// Employment Template editor: Heading / numbered Clause (any depth) / Bullet /
// unnumbered Text lines, bold-italic-underline, variable chips, clause
// cross-references and footnotes. Stored as a Quill Delta in
// `document_wording`; the server side (document_wording.py) owns validation,
// numbering and print rendering, and the CSS counters below follow the same
// numbering rule so the editor shows the real numbers.
//
// This bundle imports its own Quill so the formats registered here never leak
// into desk's Text Editor fields (or into ir's editor, which has its own copy).

import Quill from "quill";

const Parchment = Quill.import("parchment");
const Embed = Quill.import("blots/embed");
const Header = Quill.import("formats/header");

const VAR_EMBED = "drw-var";
const REF_EMBED = "drw-ref";
const NOTE_EMBED = "drw-note";
const ANCHOR_ATTR = "drw-anchor";
const INLINE = ["bold", "italic", "underline"];
const FORMATS = ["header", "list", "indent", "bold", "italic", "underline", VAR_EMBED, REF_EMBED, NOTE_EMBED, ANCHOR_ATTR];

let registered_max_indent = null;
const variable_labels = {};

function register_formats(max_indent) {
	if (registered_max_indent !== null) return;
	registered_max_indent = max_indent;

	// One heading level only: every heading is a numbered section.
	class SectionHeading extends Header {
		static create() {
			return super.create(1);
		}
	}
	SectionHeading.tagName = ["H1"];
	Quill.register(SectionHeading, true);

	// Quill ships indent 1..8; keep the whitelist in step with the server.
	const StockIndent = Quill.import("formats/indent");
	const Indent = new StockIndent.constructor("indent", "ql-indent", {
		scope: Parchment.Scope.BLOCK,
		whitelist: Array.from({ length: max_indent }, (_, i) => i + 1),
	});
	Quill.register(Indent, true);

	// Stable id on a heading/clause, so references survive renumbering.
	const Anchor = new Parchment.Attributor(ANCHOR_ATTR, "data-anchor", { scope: Parchment.Scope.BLOCK });
	Quill.register(Anchor, true);

	class VariableBlot extends Embed {
		static create(key) {
			const node = super.create(key);
			node.setAttribute("data-var", key);
			node.textContent = variable_labels[key] || key;
			return node;
		}
		static value(node) {
			return node.getAttribute("data-var");
		}
	}
	VariableBlot.blotName = VAR_EMBED;
	VariableBlot.tagName = "SPAN";
	VariableBlot.className = "drw-var";
	Quill.register(VariableBlot, true);

	class ReferenceBlot extends Embed {
		static create(value) {
			const node = super.create(value);
			node.setAttribute("data-anchor-ref", value.anchor || "");
			node.setAttribute("data-label", value.label || "");
			node.textContent = `§ ${value.label || "?"}`;
			return node;
		}
		static value(node) {
			return { anchor: node.getAttribute("data-anchor-ref"), label: node.getAttribute("data-label") };
		}
	}
	ReferenceBlot.blotName = REF_EMBED;
	ReferenceBlot.tagName = "SPAN";
	ReferenceBlot.className = "drw-ref";
	Quill.register(ReferenceBlot, true);

	// The footnote's number is a CSS counter (document order), its text the
	// tooltip; click it to edit.
	class FootnoteBlot extends Embed {
		static create(text) {
			const node = super.create(text);
			node.setAttribute("data-note", text || "");
			node.setAttribute("title", text || "");
			return node;
		}
		static value(node) {
			return node.getAttribute("data-note") || "";
		}
	}
	FootnoteBlot.blotName = NOTE_EMBED;
	FootnoteBlot.tagName = "SPAN";
	FootnoteBlot.className = "drw-note";
	Quill.register(FootnoteBlot, true);

	inject_styles(max_indent);
}

// ---- numbering (CSS counters; same rule as number_lines() in document_wording.py) ----

function inject_styles(max_indent) {
	if (document.getElementById("drw-editor-styles")) return;
	const levels = max_indent + 1; // clause level k uses counter drw-(k+1)
	const counter = (n) => `drw-${n}`;
	const clear_from = (n) =>
		Array.from({ length: levels - n + 1 }, (_, i) => `${counter(n + i)} 0`).join(" ") || "none";
	const number_for = (k) => Array.from({ length: k + 2 }, (_, i) => `counter(${counter(i)})`).join(' "." ');
	// Text starts after the widest number at that depth.
	const text_offset = (k) => `${k * 1.5 + 2 + (k + 2) * 1.1}em`;
	const root = ".drw-editor .ql-editor";

	let css = `
		${root} { counter-reset: ${Array.from({ length: levels + 1 }, (_, i) => counter(i)).join(" ")} drw-note;
			font-size: var(--text-base); line-height: 1.6; }
		${root} h1 { counter-increment: ${counter(0)}; counter-set: ${clear_from(1)};
			font-size: var(--text-lg); font-weight: 700; text-transform: uppercase; margin: 1.2em 0 0.4em;
			position: relative; padding: 0.35em 0 0 2.5em; border-top: 2px solid #e00; }
		${root} h1::before { content: counter(${counter(0)}) "."; position: absolute; left: 0; }
		${root} li[data-list] { counter-set: none; counter-increment: none; }
		${root} li[data-list] > .ql-ui:before { width: auto; margin: 0; text-align: left; font-weight: 600; }
		${root} li[data-list=bullet] > .ql-ui:before { content: "\\2022"; font-weight: 400; }
		/* Style the chip's inner (non-editable) span only: text typed next to an
		   embed lands in the outer span first, and white-space: nowrap there makes
		   Chrome type U+00A0 instead of a space. */
		${root} .drw-var > [contenteditable=false], ${root} .drw-ref > [contenteditable=false] {
			border-radius: 4px; padding: 0 4px; white-space: nowrap;
			font-size: 0.9em; background: var(--bg-blue); color: var(--text-on-blue); }
		${root} .drw-ref > [contenteditable=false] { background: var(--bg-purple); color: var(--text-on-purple); }
		${root} .drw-note > [contenteditable=false]::before {
			counter-increment: drw-note; content: counter(drw-note);
			display: inline-block; min-width: 1.4em; padding: 0 3px; border-radius: 4px; text-align: center;
			font-size: 0.75em; vertical-align: super; line-height: 1.2; cursor: pointer;
			background: var(--bg-orange); color: var(--text-on-orange); }
		.drw-editor .drw-toolbar { display: flex; flex-wrap: wrap; gap: 4px; align-items: center;
			padding: 6px; border: 1px solid var(--border-color); border-bottom: none;
			border-radius: var(--border-radius) var(--border-radius) 0 0; background: var(--subtle-fg); }
		.drw-editor .drw-toolbar .btn.active { background: var(--gray-300); }
		.drw-editor .drw-toolbar .drw-edit { display: flex; flex-wrap: wrap; gap: 4px; align-items: center; }
		.drw-editor .drw-toolbar .drw-sep { width: 1px; align-self: stretch; background: var(--border-color); margin: 0 4px; }
		/* Fixed height, scrolling inside (Quill's .ql-editor is height:100%;
		   overflow-y:auto), so the toolbar stays in reach on long documents. */
		.drw-editor .ql-container { border: 1px solid var(--border-color);
			border-radius: 0 0 var(--border-radius) var(--border-radius); font-family: inherit;
			height: max(420px, calc(100vh - 260px)); }
		.drw-editor.read-only .drw-toolbar { display: none; }
		.drw-editor.read-only .ql-container { border-radius: var(--border-radius); }
		.drw-picker { position: absolute; z-index: 1050; width: 320px; max-height: 360px; overflow: auto;
			background: var(--fg-color); border: 1px solid var(--border-color); border-radius: var(--border-radius);
			box-shadow: var(--shadow-lg); padding: 6px; }
		.drw-picker input { margin-bottom: 6px; }
		.drw-picker .drw-picker-item { padding: 4px 6px; border-radius: 4px; cursor: pointer; }
		.drw-picker .drw-picker-item:hover, .drw-picker .drw-picker-item.selected { background: var(--subtle-accent); }
		.drw-picker .drw-picker-item small { display: block; color: var(--text-muted); }
	`;
	for (let k = 0; k <= max_indent; k++) {
		const sel = k === 0 ? `${root} li[data-list=ordered]` : `${root} li[data-list=ordered].ql-indent-${k}`;
		css += `
			${sel} { counter-increment: ${counter(k + 1)}; counter-set: ${clear_from(k + 2)}; }
			${sel} > .ql-ui:before { content: ${number_for(k)}; }
		`;
		const indented = k === 0 ? "" : `.ql-indent-${k}`;
		css += `
			${root} li${indented}:not(.ql-direction-rtl) { padding-left: ${text_offset(k)}; }
			${root} li${indented} > .ql-ui { left: ${k * 1.5}em; }
			${root} li[data-list=bullet]${indented}:not(.ql-direction-rtl) { padding-left: ${k * 1.5 + 1.5}em; }
			${root} p${indented}:not(.ql-direction-rtl) { padding-left: ${text_offset(k)}; }
		`;
	}
	const style = document.createElement("style");
	style.id = "drw-editor-styles";
	style.textContent = css;
	document.head.appendChild(style);
}

// ---- line helpers ----

function line_kind(formats) {
	if (formats.header) return "heading";
	if (formats.list === "ordered") return "clause";
	if (formats.list === "bullet") return "bullet";
	return "text";
}

// Mirrors number_lines() in document_wording.py; used for the reference picker.
function numbered_lines(quill) {
	const out = [];
	let section = 0;
	let levels = [];
	for (const line of quill.getLines()) {
		const formats = line.formats();
		const kind = line_kind(formats);
		let number = null;
		if (kind === "heading") {
			section += 1;
			levels = [];
			number = String(section);
		} else if (kind === "clause") {
			const k = Number(formats.indent || 0);
			levels = levels.concat(Array(k + 1).fill(0)).slice(0, k + 1);
			levels[k] += 1;
			number = [section, ...levels].join(".");
		}
		out.push({ line, kind, number, anchor: formats[ANCHOR_ATTR] || null, text: line.domNode.innerText.trim() });
	}
	return out;
}

function new_anchor() {
	return "a" + Math.random().toString(36).slice(2, 10);
}

// ---- editor ----

class DocumentWordingEditor {
	constructor({ wrapper, config, on_change }) {
		register_formats(config.max_indent);
		config.variables.forEach((v) => (variable_labels[v.key] = v.label));

		this.config = config;
		this.on_change = on_change;
		this.last_range = null;
		this.read_only = false;

		this.$wrapper = $(wrapper).empty().addClass("drw-editor");
		this.$toolbar = $('<div class="drw-toolbar"></div>').appendTo(this.$wrapper);
		const $editor = $("<div></div>").appendTo(this.$wrapper);

		this.quill = new Quill($editor[0], {
			formats: FORMATS,
			placeholder: __(
				"Start with a Heading, then add numbered Clauses. Tab / Shift+Tab changes clause depth."
			),
			modules: {
				toolbar: false,
				keyboard: {
					bindings: {
						"list autofill": false,
						indent: false,
						outdent: false,
						tab: {
							key: "Tab",
							shiftKey: null, // Quill only matches Shift+Tab when shiftKey isn't false
							handler: (range, context) => {
								this.shift_depth(context.event && context.event.shiftKey ? -1 : 1);
								return false;
							},
						},
					},
				},
			},
		});

		this.make_toolbar();
		this.quill.on("selection-change", (range) => {
			if (range) this.last_range = range;
			this.refresh_toolbar();
		});
		this.quill.on("text-change", (delta, old, source) => {
			if (source !== "user") return;
			this.dedupe_anchors();
			this.refresh_toolbar();
			this.on_change && this.on_change(this.get_value());
			this.on_after_change && this.on_after_change();
		});
		this.quill.root.addEventListener("click", (e) => {
			const node = e.target.closest && e.target.closest(".drw-note");
			if (node && !this.read_only) this.edit_footnote(node);
		});
	}

	get_value() {
		return JSON.stringify(this.quill.getContents());
	}

	set_value(value) {
		let delta = { ops: [] };
		if (value) {
			try {
				delta = typeof value === "string" ? JSON.parse(value) : value;
			} catch (e) {
				delta = { ops: [] };
			}
		}
		this.quill.setContents(delta, "silent");
	}

	set_read_only(read_only) {
		this.read_only = read_only;
		this.$wrapper.toggleClass("read-only", read_only);
		this.quill.enable(!read_only);
	}

	range() {
		return this.quill.getSelection() || this.last_range || { index: this.quill.getLength() - 1, length: 0 };
	}

	// ---- toolbar ----

	make_toolbar() {
		const $edit = $('<div class="drw-edit"></div>').appendTo(this.$toolbar);
		const button = (label, title, action) =>
			$(`<button type="button" class="btn btn-default btn-xs" title="${title}">${label}</button>`)
				.on("mousedown", (e) => e.preventDefault()) // keep the editor selection
				.on("click", action)
				.appendTo($edit);
		const sep = () => $('<span class="drw-sep"></span>').appendTo($edit);

		this.buttons = {
			heading: button(__("Heading"), __("Numbered section heading"), () => this.set_line_kind("heading")),
			clause: button(__("Clause"), __("Numbered clause"), () => this.set_line_kind("clause")),
			bullet: button(__("Bullet"), __("Unnumbered bullet point"), () => this.set_line_kind("bullet")),
			text: button(__("Text"), __("Unnumbered text"), () => this.set_line_kind("text")),
		};
		sep();
		button(frappe.utils.icon("list-indent-decrease", "sm"), __("Up a level (Shift+Tab)"), () => this.shift_depth(-1));
		button(frappe.utils.icon("list-indent-increase", "sm"), __("Down a level (Tab)"), () => this.shift_depth(1));
		sep();
		Object.assign(this.buttons, {
			bold: button("<b>B</b>", __("Bold (Ctrl+B)"), () => this.toggle_inline("bold")),
			italic: button("<i>I</i>", __("Italic (Ctrl+I)"), () => this.toggle_inline("italic")),
			underline: button("<u>U</u>", __("Underline (Ctrl+U)"), () => this.toggle_inline("underline")),
		});
		sep();
		button(__("Insert Footnote"), __("Add a numbered footnote at the cursor"), () => this.insert_footnote());
		const $ref = button(__("Insert Reference"), __("Insert the number of another heading or clause"), () =>
			this.open_reference_picker($ref)
		);
		const $var = button(__("Insert Variable"), __("Insert a value from this register entry"), () =>
			this.open_variable_picker($var)
		);
	}

	refresh_toolbar() {
		if (!this.buttons) return;
		const range = this.quill.getSelection();
		const formats = range ? this.quill.getFormat(range) : {};
		const kind = line_kind(formats);
		["heading", "clause", "bullet", "text"].forEach((k) =>
			this.buttons[k].toggleClass("active", range != null && kind === k)
		);
		INLINE.forEach((f) => this.buttons[f].toggleClass("active", !!formats[f]));
	}

	set_line_kind(kind) {
		const { index, length } = this.range();
		if (kind === "heading") {
			this.quill.formatLine(index, length, { header: 1, indent: false }, "user");
		} else if (kind === "clause") {
			this.quill.formatLine(index, length, { list: "ordered" }, "user");
		} else if (kind === "bullet") {
			this.quill.formatLine(index, length, { list: "bullet" }, "user");
		} else {
			this.quill.formatLine(index, length, { header: false, list: false }, "user");
		}
		this.quill.setSelection(index, length, "silent");
	}

	shift_depth(step) {
		const { index, length } = this.range();
		this.quill.getLines(index, length || 1).forEach((line) => {
			const formats = line.formats();
			if (formats.header) return;
			const current = Number(formats.indent || 0);
			const next = Math.max(0, Math.min(current + step, this.config.max_indent));
			if (next !== current) {
				this.quill.formatLine(this.quill.getIndex(line), 1, "indent", next || false, "user");
			}
		});
	}

	toggle_inline(format) {
		const range = this.range();
		const current = this.quill.getFormat(range)[format];
		this.quill.format(format, !current, "user");
		this.refresh_toolbar();
	}

	// ---- footnotes ----

	prompt_footnote(text, title, callback) {
		frappe.prompt(
			[{ fieldname: "text", fieldtype: "Small Text", label: __("Footnote"), reqd: 1, default: text || "" }],
			(values) => callback((values.text || "").replace(/\s+/g, " ").trim()),
			title,
			__("Save")
		);
	}

	insert_footnote() {
		const { index, length } = this.range();
		this.prompt_footnote("", __("Insert Footnote"), (text) => {
			if (!text) return;
			const at = index + length;
			this.quill.insertEmbed(at, NOTE_EMBED, text, "user");
			this.quill.setSelection(at + 1, 0, "user");
		});
	}

	edit_footnote(node) {
		const blot = Quill.find(node, true);
		if (!blot) return;
		const index = this.quill.getIndex(blot);
		this.prompt_footnote(node.getAttribute("data-note"), __("Edit Footnote"), (text) => {
			this.quill.deleteText(index, 1, "user");
			if (text) this.quill.insertEmbed(index, NOTE_EMBED, text, "user");
			this.quill.setSelection(index + (text ? 1 : 0), 0, "user");
		});
	}

	// ---- variables ----

	open_variable_picker($anchor) {
		const items = this.config.variables.map((v) => ({
			label: v.label,
			hint: v.description,
			search: `${v.label} ${v.key}`,
			pick: () => {
				const { index } = this.range();
				this.quill.insertEmbed(index, VAR_EMBED, v.key, "user");
				this.quill.setSelection(index + 1, 0, "user");
			},
		}));
		this.open_picker($anchor, items, __("Search variables"));
	}

	// ---- references ----

	insert_reference(target) {
		let anchor = target.anchor;
		if (!anchor) {
			anchor = new_anchor();
			this.quill.formatLine(this.quill.getIndex(target.line), 1, ANCHOR_ATTR, anchor, "user");
		}
		const label = target.kind === "heading" ? target.text : `${target.number} ${target.text}`;
		const { index } = this.range();
		this.quill.insertEmbed(index, REF_EMBED, { anchor, label: label.slice(0, 60) }, "user");
		this.quill.setSelection(index + 1, 0, "user");
	}

	open_reference_picker($anchor) {
		const targets = numbered_lines(this.quill).filter((l) => l.number);
		if (!targets.length) {
			frappe.show_alert({ message: __("Add a Heading or Clause first."), indicator: "orange" });
			return;
		}
		const items = targets.map((t) => ({
			label: `${t.number}  ${t.text || __("(empty)")}`.slice(0, 90),
			search: `${t.number} ${t.text}`,
			pick: () => this.insert_reference(t),
		}));
		this.open_picker($anchor, items, __("Search headings and clauses"));
	}

	// Enter on a heading/clause copies its line formats (anchor included) to
	// the new line; the anchor belongs to the first one.
	dedupe_anchors() {
		const seen = new Set();
		for (const line of this.quill.getLines()) {
			const anchor = line.formats()[ANCHOR_ATTR];
			if (!anchor) continue;
			if (seen.has(anchor)) {
				this.quill.formatLine(this.quill.getIndex(line), 1, ANCHOR_ATTR, false, "silent");
			} else {
				seen.add(anchor);
			}
		}
	}

	// ---- shared picker popover ----

	open_picker($anchor, items, placeholder) {
		this.close_picker();
		const $picker = $(`<div class="drw-picker">
			<input type="text" class="form-control input-xs" placeholder="${placeholder}">
			<div class="drw-picker-list"></div>
		</div>`).appendTo(document.body);
		const offset = $anchor.offset();
		$picker.css({ top: offset.top + $anchor.outerHeight() + 4, left: offset.left });

		const $list = $picker.find(".drw-picker-list");
		let visible = [];
		let selected = 0;
		const highlight = () => visible.forEach((v, i) => v.$item.toggleClass("selected", i === selected));
		const render = (term) => {
			term = (term || "").toLowerCase();
			$list.empty();
			visible = [];
			items.forEach((item) => {
				if (term && !item.search.toLowerCase().includes(term)) return;
				const $item = $('<div class="drw-picker-item"></div>').text(item.label).appendTo($list);
				if (item.hint) $("<small></small>").text(item.hint).appendTo($item);
				const i = visible.length;
				$item.on("mousedown", (e) => {
					e.preventDefault();
					this.choose(visible[i]);
				});
				visible.push({ item, $item });
			});
			selected = 0;
			highlight();
		};

		const $input = $picker.find("input");
		$input.on("input", () => render($input.val()));
		$input.on("keydown", (e) => {
			if (e.key === "ArrowDown" || e.key === "ArrowUp") {
				selected = Math.max(0, Math.min(visible.length - 1, selected + (e.key === "ArrowDown" ? 1 : -1)));
				highlight();
				visible[selected] && visible[selected].$item[0].scrollIntoView({ block: "nearest" });
				e.preventDefault();
			} else if (e.key === "Enter") {
				visible[selected] && this.choose(visible[selected]);
				e.preventDefault();
			} else if (e.key === "Escape") {
				this.close_picker();
				this.quill.focus();
			}
		});
		render("");
		$input.trigger("focus");

		this.$picker = $picker;
		setTimeout(() => {
			$(document).on("mousedown.drw-picker", (e) => {
				if (!$(e.target).closest(".drw-picker").length) this.close_picker();
			});
		});
	}

	choose(entry) {
		this.close_picker();
		this.quill.focus();
		entry.item.pick();
	}

	close_picker() {
		$(document).off("mousedown.drw-picker");
		this.$picker && this.$picker.remove();
		this.$picker = null;
	}
}

// ---- form glue ----

let config_promise = null;

function get_config() {
	if (!config_promise) {
		config_promise = frappe
			.xcall("safety.safety.doctype.document_register.document_register.get_editor_config")
			.catch((e) => {
				config_promise = null;
				throw e;
			});
	}
	return config_promise;
}

async function attach(frm, { html_field = "contents_editor", value_field = "document_wording" } = {}) {
	const config = await get_config();
	const field = frm.fields_dict[html_field];
	if (!field) return;

	let editor = frm.__drw_editor;
	if (!editor || !document.body.contains(editor.$wrapper[0]) || editor.$wrapper[0] !== field.$wrapper[0]) {
		editor = frm.__drw_editor = new DocumentWordingEditor({
			wrapper: field.$wrapper,
			config,
			on_change: (value) => {
				editor.last_synced = value;
				frm.set_value(value_field, value);
			},
		});
		editor.doc_name = null;
	}

	// Reload content on a different document or a server-side change (save
	// re-cleans the wording); leave it alone while it's the user's own edit.
	const value = frm.doc[value_field] || "";
	if (editor.doc_name !== frm.doc.name || !same_content(value, editor.last_synced)) {
		editor.set_value(value);
		editor.last_synced = value;
		editor.doc_name = frm.doc.name;
	}
	editor.set_read_only(frm.doc.docstatus !== 0 || !frappe.model.can_write(frm.doctype, frm.docname));
	return editor;
}

function same_content(a, b) {
	if (a === b) return true;
	try {
		return JSON.stringify(JSON.parse(a || "{}")) === JSON.stringify(JSON.parse(b || "{}"));
	} catch (e) {
		return false;
	}
}

frappe.provide("safety.document_register_editor");
Object.assign(safety.document_register_editor, { attach, DocumentWordingEditor });
