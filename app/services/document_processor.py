import math
import os
import re
from io import BytesIO
from statistics import median
from threading import Lock
from typing import Any

import docx
import pymupdf
from docx.table import Table
from docx.text.paragraph import Paragraph
from markdown_it import MarkdownIt

HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
SETEXT = re.compile(r"^\s{0,3}(=+|-{2,})\s*$")
FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")

# PyMuPDF calls must not overlap within a process.
_pdf_lock = Lock()


class PdfPreviewBusy(Exception):
    pass


def text_blocks(text: str) -> list[dict]:
    """Split plain text into paragraphs and Markdown headings, preserving fenced code."""
    blocks, body = [], []
    lines = text.splitlines()
    fence = None
    index = 0

    def flush():
        if body:
            blocks.append({"text": "\n".join(body).strip()})
            body.clear()

    while index < len(lines):
        line = lines[index]
        marker = FENCE.match(line)
        if marker:
            token = marker[1]
            if fence is None:
                fence = token
            elif token[0] == fence[0] and len(token) >= len(fence) and not line[marker.end():].strip():
                fence = None
            body.append(line)
        elif fence:
            body.append(line)
        elif match := HEADING.match(line):
            flush()
            blocks.append({"text": match[2], "level": len(match[1])})
        elif line.strip() and index + 1 < len(lines) and (match := SETEXT.match(lines[index + 1])):
            flush()
            blocks.append({"text": line.strip(), "level": 1 if match[1][0] == "=" else 2})
            index += 1
        elif not line.strip():
            flush()
        else:
            body.append(line)
        index += 1
    flush()
    return blocks


def _metadata(properties: dict) -> dict[str, str]:
    return {key: value.replace("\x00", "").strip()[:512] for key, value in properties.items()
            if isinstance(value, str) and value.strip()}


def _pdf_box(page, line) -> list[float] | None:
    if tuple(line.get("dir", ())) != (1.0, 0.0):
        return None
    bounds = page.rect
    box = pymupdf.Rect(line["bbox"]) * page.rotation_matrix
    if box.is_empty or not bounds.contains(box) or not all(math.isfinite(value) for value in box):
        return None
    coords = ((box.x0 - bounds.x0) / bounds.width, (box.y0 - bounds.y0) / bounds.height,
              (box.x1 - bounds.x0) / bounds.width, (box.y1 - bounds.y0) / bounds.height)
    return [round(value, 6) for value in coords]


def _pdf_blocks(page, infer_headings: bool) -> list[dict]:
    flags = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES
    raw = page.get_text("dict", flags=flags, sort=True)["blocks"]
    lines = [line for block in raw if block.get("type") == 0 for line in block.get("lines", []) if line.get("spans")]
    sizes = [float(span["size"]) for line in lines for span in line["spans"] if span["text"].strip()]
    body_size = median(sizes) if sizes else 0
    blocks = []
    for line in lines:
        text = "".join(span["text"] for span in line["spans"]).strip()
        if not text:
            continue
        block = {"text": text, "box": _pdf_box(page, line)}
        if (infer_headings and body_size and len(text) <= 120
                and min(span["size"] for span in line["spans"]) >= body_size * 1.25):
            block["level"] = 1
        blocks.append(block)
    return blocks


def _pdf_outline_blocks(blocks, bookmarks, previous):
    remaining = list(bookmarks)
    for block in blocks:
        label = " ".join(block["text"].casefold().split())
        match = next((entry for entry in remaining if label == " ".join(entry[1].casefold().split())), None)
        if match:
            block["level"] = match[0]
            remaining.remove(match)
    if len(bookmarks) == 1 and remaining:
        # A page-level destination without a matching text heading establishes a page-level section.
        level, title = remaining[0]
        return [(depth, name) for depth, name in previous if depth < level] + [(level, title)]
    return list(previous)


class DocumentProcessor:
    SUPPORTED_EXTENSIONS = {"pdf", "docx", "txt"}

    @classmethod
    def is_supported(cls, file_type: str) -> bool:
        return file_type.lower() in cls.SUPPORTED_EXTENSIONS

    @classmethod
    def extract_text(cls, file_path: str, file_type: str) -> list[dict[str, Any]]:
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"File not found at path: {file_path}")
        normalized = file_type.lower().lstrip(".")
        if not cls.is_supported(normalized):
            raise ValueError(f"Unsupported document format: '{normalized}'. Allowed: PDF, DOCX, TXT.")
        return {"pdf": cls._extract_pdf, "docx": cls._extract_docx, "txt": cls._extract_txt}[normalized](file_path)

    @staticmethod
    def _extract_pdf(file_path: str, max_pages: int = 1000, max_chars: int = 4000000) -> list[dict]:
        with _pdf_lock, pymupdf.open(file_path) as document:
            if document.needs_pass or len(document) > max_pages:
                raise ValueError("PDF is encrypted or exceeds the page limit.")
            outline: dict[int, list[tuple[int, str]]] = {}
            for level, title, page_number in document.get_toc():
                title = title.replace("\x00", "").strip()[:1024]
                if page_number >= 1 and title:
                    outline.setdefault(page_number, []).append((level, title))
            metadata = _metadata({key: (document.metadata or {}).get(key)
                                  for key in ("title", "author", "subject", "keywords")})
            pages, headings = [], []
            remaining = max_chars
            for page_number, page in enumerate(document, 1):
                blocks = _pdf_blocks(page, infer_headings=not outline)
                extracted = {"text": "\n".join(block["text"] for block in blocks), "blocks": blocks,
                             "page_number": page_number}
                remaining -= len(extracted["text"])
                if remaining < 0:
                    raise ValueError("PDF exceeds the extracted text limit.")
                if outline:
                    bookmarks = outline.get(page_number, [])
                    extracted["outline"] = _pdf_outline_blocks(blocks, bookmarks, headings)
                    for level, title in bookmarks:
                        headings = [(depth, name) for depth, name in headings if depth < level] + [(level, title)]
                pages.append(extracted)
            if pages:
                pages[0]["metadata"] = metadata
            return pages

    @staticmethod
    def render_pdf_page(file_path, page_number: int) -> bytes:
        if not _pdf_lock.acquire(blocking=False):
            raise PdfPreviewBusy
        try:
            with pymupdf.open(file_path) as pdf:
                if not 1 <= page_number <= len(pdf):
                    raise IndexError("PDF page not found.")
                page = pdf[page_number - 1]
                largest = max(page.rect.width, page.rect.height)
                if largest <= 0 or not math.isfinite(largest):
                    raise ValueError("Invalid page dimensions.")
                scale = min(2.0, 1600 / largest)
                return page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False, annots=False).tobytes("png")
        finally:
            _pdf_lock.release()

    @staticmethod
    def render_report(markdown: str) -> bytes:
        html = MarkdownIt("commonmark", {"html": False}).enable("table").disable(["image", "link"]).render(markdown)
        if not _pdf_lock.acquire(blocking=False):
            raise PdfPreviewBusy
        try:
            page = pymupdf.paper_rect("a4")
            inner = page + (45, 45, -45, -45)
            with BytesIO() as output:
                writer = pymupdf.DocumentWriter(output)
                try:
                    story = pymupdf.Story(html, user_css="body { font-family: sans-serif; font-size: 11pt; }")
                    for _ in range(30):
                        device = writer.begin_page(page)
                        more, _ = story.place(inner)
                        story.draw(device)
                        writer.end_page()
                        if not more:
                            break
                    else:
                        raise ValueError("The report exceeds the PDF export page limit.")
                finally:
                    writer.close()
                return output.getvalue()
        finally:
            _pdf_lock.release()

    @staticmethod
    def _extract_docx(file_path: str) -> list[dict]:
        document = docx.Document(file_path)
        blocks = []
        for element in document.element.body.iterchildren():
            if element.tag.endswith("}p"):
                paragraph = Paragraph(element, document)
                text = paragraph.text.strip()
                if not text:
                    continue
                style = paragraph.style.name if paragraph.style else ""
                heading = re.fullmatch(r"Heading ([1-9])", style, re.IGNORECASE)
                entry = {"text": text}
                if heading or style == "Title":
                    entry["level"] = int(heading[1]) if heading else 1
                blocks.append(entry)
            elif element.tag.endswith("}tbl"):
                for row in Table(element, document).rows:
                    value = " | ".join(cell.text.strip() for cell in row.cells).strip(" |")
                    if value:
                        blocks.append({"text": value})
        props = document.core_properties
        metadata = _metadata({key: getattr(props, key, None) for key in ("title", "author", "subject", "keywords")})
        return [{"text": "\n\n".join(block["text"] for block in blocks), "blocks": blocks, "page_number": None,
                 "metadata": metadata}]

    @staticmethod
    def _extract_txt(file_path: str) -> list[dict]:
        with open(file_path, encoding="utf-8", errors="replace") as stream:
            text = stream.read().strip()
        return [{"text": text, "blocks": text_blocks(text), "page_number": None}]
