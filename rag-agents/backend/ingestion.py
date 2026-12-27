"""Bounded, in-memory file conversion and parent/leaf splitting."""

import re
import unicodedata
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from defusedxml import ElementTree
from pypdf import PdfReader

from . import semantic
from .guards import screen_context

MAX_BYTES = 10 * 1024 * 1024
MAX_CHARS = 500_000
MAX_CHUNKS = 1000


class UploadError(ValueError):
    """The message can be displayed without exposing parser internals or input."""


def check_upload(name: str, data: bytes) -> str:
    if not data or len(data) > MAX_BYTES:
        raise UploadError("Select a non-empty file up to 10 MiB.")
    name = unicodedata.normalize("NFKC", name).strip()
    if (
        not name
        or len(name) > 200
        or re.search(r"[/\\\x00-\x1f]", name)
        or screen_context(name) != name
    ):
        raise UploadError("Rename this file using a simple filename and try again.")
    if Path(name).suffix.lower() not in {".md", ".txt", ".pdf", ".docx"}:
        raise UploadError("Choose a Markdown, TXT, PDF or DOCX file.")
    return name


def _docx(data: bytes) -> str:
    # Read only the document body. Never extract files, render objects, or follow links.
    with ZipFile(BytesIO(data)) as archive:
        info = archive.getinfo("word/document.xml")
        if info.file_size > 12 * 1024 * 1024:
            raise UploadError("The uncompressed document body is too large.")
        root = ElementTree.fromstring(archive.read(info), forbid_dtd=True)
    paragraphs = []
    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1]
        if tag == "t":
            paragraphs.append(element.text or "")
        elif tag in {"p", "br", "tab"}:
            paragraphs.append({"p": "\n\n", "br": "\n", "tab": "\t"}[tag])
        elif tag == "pStyle":
            style = next(
                (v for k, v in element.attrib.items() if k.rsplit("}", 1)[-1] == "val"), ""
            )
            if heading := re.fullmatch(r"Heading\s*([1-6])", style, re.IGNORECASE):
                paragraphs.append("#" * int(heading[1]) + " ")
    return "".join(paragraphs)


def _pdf(data: bytes) -> str:
    if not data.startswith(b"%PDF-"):
        raise UploadError("Select a valid PDF file.")
    reader = PdfReader(BytesIO(data))
    if reader.is_encrypted or len(reader.pages) > 250:
        raise UploadError("Select an unlocked PDF with at most 250 pages.")
    pages, total = [], 0
    for page in reader.pages:
        pages.append(page.extract_text() or "")
        total += len(pages[-1])
        if total > MAX_CHARS:
            raise UploadError("Split this PDF into smaller files.")
    return "\n\n".join(pages)


def _extract(name: str, data: bytes) -> str:
    try:
        if name.lower().endswith(".pdf"):
            text = _pdf(data)
        elif name.lower().endswith(".docx"):
            text = _docx(data)
        else:
            text = data.decode("utf-8-sig")
    except UploadError:
        raise
    except Exception:  # noqa: BLE001 - sanitize parser errors at the upload boundary.
        raise UploadError(
            "Cannot read this file. Check its format or export as UTF-8 text."
        ) from None
    if len(text) > MAX_CHARS:
        raise UploadError("Split this document into files of at most 500,000 characters.")
    if "\x00" in text or not text.strip():
        raise UploadError("No readable text found. For scanned files, run OCR first.")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = "\n".join(" ".join(line.split()) for line in text.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", text.strip())


def _windows(text: str, words: int):
    # Bound long tokens too, so an unbroken sequence cannot exceed the guard's limit.
    tokens = list(re.finditer(r"\S{1,64}", text))
    start = 0
    while start < len(tokens):
        end = min(len(tokens), start + words)
        while tokens[end - 1].end() - tokens[start].start() > 6000:
            end -= 1
        yield text[tokens[start].start() : tokens[end - 1].end()]
        if end == len(tokens):
            break
        start = max(start + 1, end - 15)


def split(name: str, data: bytes, *, semantic_splitter=None) -> list[tuple[str, str]]:
    """Screen the entire upload before any text reaches the embedding model."""
    text = _extract(name, data)
    if semantic_splitter is not None:
        # Overlapping checks catch instructions straddling a section boundary.
        if any(not screen_context(block) for block in _windows(text, 400)):
            raise UploadError("This document contains potentially unsafe instructions.")
        parents = semantic.parents(text)
    else:
        parents = _windows(text.replace("\n\n", "\n"), 400)
    screened = []
    for parent in parents:
        clean = screen_context(parent)
        if not clean:
            raise UploadError("This document contains potentially unsafe instructions.")
        screened.append(clean)
        if len(screened) > MAX_CHUNKS:
            raise UploadError("Split this file into smaller sections before embedding.")
    leaves = []
    for clean in screened:
        chunks = semantic_splitter(clean) if semantic_splitter is not None else _windows(clean, 100)
        leaves.extend((leaf, clean) for leaf in chunks)
        if len(leaves) > MAX_CHUNKS:
            raise UploadError("Split this file into smaller sections before embedding.")
    if not leaves:
        raise UploadError("No readable text found.")
    return leaves
