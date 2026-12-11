"""Render Markdown as PDF with fpdf2.

Converts the Markdown subset that LLMs typically write (headings, paragraphs,
bullet and numbered lists, tables, code blocks, horizontal rules, bold, italic,
inline code, links) to simple HTML and lets ``FPDF.write_html`` lay it out.

Uses the built-in Helvetica font, so no font files are needed (works the same
locally and in the slim Cloud Run image). Built-in fonts only cover Western
European characters (windows-1252: umlauts, €, dashes, quotes); anything else,
such as emojis, is dropped.
"""

from __future__ import annotations

import html
import re

from fpdf import FPDF

_ENCODING = "windows-1252"

# Characters LLMs like to use that windows-1252 lacks, mapped to look-alikes.
_REPLACEMENTS = str.maketrans({
    "→": "->", "←": "<-", "✓": "v", "✔": "v", "✗": "x", "✘": "x",
    "≈": "~", "≥": ">=", "≤": "<=", "−": "-", " ": " ",
})

_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_BULLET = re.compile(r"^\s*[-*+]\s+(.*)$")
_NUMBERED = re.compile(r"^\s*\d+[.)]\s+(.*)$")
_HR = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
_TABLE_SEPARATOR = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")


def _to_pdf_charset(text: str) -> str:
    """Replace or drop characters the built-in PDF fonts cannot encode."""
    text = text.translate(_REPLACEMENTS)
    return text.encode(_ENCODING, errors="ignore").decode(_ENCODING)


def _inline(text: str) -> str:
    """Convert inline Markdown (code, bold, italic, links) to HTML."""
    text = html.escape(text, quote=False)
    # Protect code spans so their content isn't formatted.
    codes: list[str] = []

    def _stash(match: re.Match) -> str:
        codes.append(match.group(1))
        return f"\x00{len(codes) - 1}\x00"

    text = re.sub(r"`([^`]+)`", _stash, text)
    text = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: f"<b>{m.group(1) or m.group(2)}</b>", text)
    text = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?!\w)", r"<i>\1</i>", text)
    text = re.sub(r"(?<!\w)_(?!\s)(.+?)(?<!\s)_(?!\w)", r"<i>\1</i>", text)
    text = re.sub(
        r"\[([^\]]+)\]\(([^)\s]+)\)",
        lambda m: f'<a href="{html.escape(m.group(2))}">{m.group(1)}</a>',
        text,
    )
    return re.sub(r"\x00(\d+)\x00", lambda m: f"<code>{codes[int(m.group(1))]}</code>", text)


def _table_cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _plain(text: str) -> str:
    """Strip inline Markdown markers, keeping link texts."""
    text = re.sub(r"\[([^\]]+)\]\([^)\s]+\)", r"\1", text)
    return re.sub(r"\*\*|__|(?<!\w)[*_`]|[*_`](?!\w)", "", text)


def _cell(text: str) -> str:
    """HTML for a table cell.

    fpdf2 cannot mix formatting inside a cell ("Unsupported nested HTML tags"),
    so cells are plain text – bold only if the whole cell is bold.
    """
    bold = re.fullmatch(r"\*\*(.+)\*\*|__(.+)__", text)
    content = html.escape(_plain(text), quote=False)
    return f"<b>{content}</b>" if bold else content


def markdown_to_html(markdown: str) -> str:
    """Convert a Markdown document to the HTML subset supported by fpdf2."""
    lines = markdown.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    paragraph: list[str] = []
    list_tag: str | None = None
    i = 0

    def flush_paragraph() -> None:
        if paragraph:
            out.append(f"<p>{'<br>'.join(_inline(line) for line in paragraph)}</p>")
            paragraph.clear()

    def close_list() -> None:
        nonlocal list_tag
        if list_tag:
            out.append(f"</{list_tag}>")
            list_tag = None

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        # Fenced code block
        if stripped.startswith("```"):
            flush_paragraph()
            close_list()
            code: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(html.escape(lines[i], quote=False))
                i += 1
            out.append(f"<pre>{chr(10).join(code)}</pre>")
            i += 1
            continue

        # Table: header row followed by a |---|---| separator row
        if "|" in stripped and i + 1 < len(lines) and _TABLE_SEPARATOR.match(lines[i + 1]):
            flush_paragraph()
            close_list()
            header = _table_cells(stripped)
            rows: list[list[str]] = []
            i += 2
            while i < len(lines) and "|" in lines[i]:
                rows.append(_table_cells(lines[i]))
                i += 1
            cols = len(header)
            # One string without whitespace between tags (no stray text in the table).
            table = ['<table border="1"><tr>']
            table.extend(f"<th>{html.escape(_plain(cell), quote=False)}</th>" for cell in header)
            table.append("</tr>")
            for row in rows:
                row = (row + [""] * cols)[:cols]  # fpdf2 needs equal column counts
                table.append("<tr>" + "".join(f"<td>{_cell(cell)}</td>" for cell in row) + "</tr>")
            table.append("</table>")
            out.append("".join(table))
            continue

        if not stripped:
            flush_paragraph()
            close_list()
        elif match := _HEADING.match(stripped):
            flush_paragraph()
            close_list()
            level = len(match.group(1))
            out.append(f"<h{level}>{_inline(match.group(2))}</h{level}>")
        elif _HR.match(stripped):
            flush_paragraph()
            close_list()
            out.append("<hr>")
        elif (match := _BULLET.match(line)) or (match := _NUMBERED.match(line)):
            flush_paragraph()
            tag = "ul" if _BULLET.match(line) else "ol"
            if list_tag != tag:
                close_list()
                out.append(f"<{tag}>")
                list_tag = tag
            out.append(f"<li>{_inline(match.group(1))}</li>")
        elif stripped.startswith(">"):
            flush_paragraph()
            close_list()
            out.append(f"<blockquote>{_inline(stripped.lstrip('> '))}</blockquote>")
        else:
            close_list()
            paragraph.append(stripped)
        i += 1

    flush_paragraph()
    close_list()
    return "\n".join(out)


def markdown_to_pdf(markdown: str, title: str = "") -> bytes:
    """Render *markdown* as an A4 PDF and return the PDF bytes."""
    pdf = FPDF(format="A4")
    pdf.core_fonts_encoding = _ENCODING
    pdf.set_title(_to_pdf_charset(title))
    pdf.set_creator("Agentic AI Engineering")
    pdf.set_margins(20, 20, 20)
    pdf.set_auto_page_break(auto=True, margin=20)
    pdf.add_page()
    pdf.set_font("Helvetica", size=11)
    # fpdf2's default bullet for built-in fonts is the pre-encoded byte "\x95",
    # which only works with latin-1. With windows-1252 we pass the real bullet
    # character, which encodes to that same byte.
    pdf.write_html(_to_pdf_charset(markdown_to_html(markdown)), ul_bullet_char="•")
    return bytes(pdf.output())
