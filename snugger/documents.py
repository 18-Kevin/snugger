"""Local document extraction, page references and indexing.

Only files the person chooses are read. Nothing is uploaded. PDF and Office
readers are optional at runtime: when one is missing the caller gets a plain
explanation instead of a crash. OCR is used only when the person asks for it
and a local Tesseract installation is available.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

TEXT_SUFFIXES = {
    ".txt",
    ".md",
    ".csv",
    ".tsv",
    ".json",
    ".log",
    ".py",
    ".html",
    ".htm",
    ".xml",
    ".yaml",
    ".yml",
    ".ini",
    ".cfg",
    ".rst",
}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
OFFICE_SUFFIXES = {".docx", ".xlsx", ".xlsm", ".pptx"}
SUPPORTED_SUFFIXES = TEXT_SUFFIXES | IMAGE_SUFFIXES | OFFICE_SUFFIXES | {".pdf"}
MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_INDEX_CHARS = 1_800_000
CHUNK_SIZE = 1400
CHUNK_OVERLAP = 120


class DocumentError(RuntimeError):
    """A document could not be read, with a message safe to show a person."""


@dataclass
class PageText:
    number: int
    text: str
    heading: str = ""


@dataclass
class DocumentText:
    path: Path
    title: str
    suffix: str
    pages: list[PageText] = field(default_factory=list)
    ocr_used: bool = False
    warning: str = ""

    @property
    def text(self) -> str:
        return "\n\n".join(page.text for page in self.pages if page.text.strip())

    @property
    def page_count(self) -> int:
        return max(1, len(self.pages))

    def page_numbers(self) -> list[int]:
        return [page.number for page in self.pages]


def is_supported(path: Path | str) -> bool:
    return Path(path).suffix.lower() in SUPPORTED_SUFFIXES


def parse_pages(raw: str, available: Iterable[int]) -> list[int]:
    """Turn '1-3, 5' into page numbers that exist in the document."""
    allowed = sorted({int(number) for number in available})
    if not raw or not str(raw).strip():
        return allowed
    wanted: set[int] = set()
    for part in re.split(r"[,\s]+", str(raw).strip()):
        if not part:
            continue
        if "-" in part:
            start_text, _, end_text = part.partition("-")
            try:
                start, end = int(start_text), int(end_text)
            except ValueError:
                continue
            if start > end:
                start, end = end, start
            wanted.update(range(start, end + 1))
        else:
            try:
                wanted.add(int(part))
            except ValueError:
                continue
    return [number for number in allowed if number in wanted]


def ocr_status() -> tuple[bool, str]:
    """Whether local OCR can run, and a short reason for the interface."""
    try:
        import pytesseract  # type: ignore
    except Exception:
        return False, "OCR needs the optional pytesseract package."
    try:
        pytesseract.get_tesseract_version()
    except Exception:
        return False, (
            "OCR needs the Tesseract program installed locally. "
            "Snugger will still read documents that already contain text."
        )
    return True, "Local OCR is available."


def _ocr_image(image: Any) -> tuple[str, str]:
    try:
        import pytesseract  # type: ignore
    except Exception:
        return "", "OCR needs the optional pytesseract package."
    try:
        return str(pytesseract.image_to_string(image) or "").strip(), ""
    except Exception as exc:
        return "", f"OCR could not read this image: {exc}"


def _render_pdf_page(path: Path, index: int) -> Any:
    try:
        import pypdfium2 as pdfium  # type: ignore
    except Exception as exc:
        raise DocumentError(
            "This PDF page has no selectable text. Install pypdfium2 and Tesseract "
            "to OCR scanned pages."
        ) from exc
    try:
        document = pdfium.PdfDocument(str(path))
        page = document[index]
        bitmap = page.render(scale=2)
        return bitmap.to_pil()
    except Exception as exc:
        raise DocumentError(f"Could not render page {index + 1}: {exc}") from exc


def _read_pdf(path: Path, max_pages: int, allow_ocr: bool) -> tuple[list[PageText], bool, str]:
    try:
        from PyPDF2 import PdfReader
    except Exception as exc:
        raise DocumentError("Reading PDFs needs the PyPDF2 package.") from exc
    try:
        reader = PdfReader(str(path))
    except Exception as exc:
        raise DocumentError(f"Could not open this PDF: {exc}") from exc
    pages: list[PageText] = []
    used_ocr = False
    warnings: list[str] = []
    for index, page in enumerate(reader.pages[: max(1, max_pages)]):
        try:
            text = str(page.extract_text() or "").strip()
        except Exception:
            text = ""
        if not text and allow_ocr:
            try:
                image = _render_pdf_page(path, index)
                text, warning = _ocr_image(image)
                if warning:
                    warnings.append(warning)
                used_ocr = used_ocr or bool(text)
            except DocumentError as exc:
                warnings.append(str(exc))
        pages.append(PageText(number=index + 1, text=text))
    return pages, used_ocr, warnings[0] if warnings else ""


def _read_docx(path: Path) -> list[PageText]:
    try:
        import docx
    except Exception as exc:
        raise DocumentError("Reading Word files needs the python-docx package.") from exc
    try:
        document = docx.Document(str(path))
    except Exception as exc:
        raise DocumentError(f"Could not open this Word file: {exc}") from exc
    lines: list[str] = []
    heading = ""
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if not text:
            continue
        style = str(getattr(paragraph.style, "name", "") or "")
        if style.lower().startswith("heading"):
            heading = text
            lines.append(f"\n[{text}]")
        else:
            lines.append(text)
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                lines.append(" | ".join(cells))
    body = "\n".join(lines).strip()
    return [PageText(number=1, text=body, heading=heading)]


def _read_xlsx(path: Path, max_rows: int = 200) -> list[PageText]:
    try:
        import openpyxl
    except Exception as exc:
        raise DocumentError("Reading spreadsheets needs the openpyxl package.") from exc
    try:
        workbook = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
    except Exception as exc:
        raise DocumentError(f"Could not open this spreadsheet: {exc}") from exc
    pages: list[PageText] = []
    for index, sheet in enumerate(workbook.worksheets[:40]):
        lines = []
        for row in sheet.iter_rows(min_row=1, max_row=max_rows, values_only=True):
            cells = [str(cell) for cell in row if cell is not None]
            if cells:
                lines.append(" | ".join(cells))
        pages.append(
            PageText(
                number=index + 1,
                heading=str(sheet.title),
                text="\n".join(lines),
            )
        )
    return pages


def _read_pptx(path: Path) -> list[PageText]:
    try:
        import pptx  # type: ignore
    except Exception as exc:
        raise DocumentError(
            "Reading PowerPoint files needs the optional python-pptx package."
        ) from exc
    try:
        presentation = pptx.Presentation(str(path))
    except Exception as exc:
        raise DocumentError(f"Could not open this presentation: {exc}") from exc
    pages: list[PageText] = []
    for index, slide in enumerate(presentation.slides):
        title = ""
        lines: list[str] = []
        for shape in slide.shapes:
            text = str(getattr(shape, "text", "") or "").strip()
            if not text:
                continue
            if not title and getattr(shape, "is_placeholder", False):
                title = text
            lines.append(text)
        pages.append(
            PageText(
                number=index + 1,
                heading=title,
                text="\n".join(lines),
            )
        )
    return pages


def _read_image(path: Path) -> tuple[list[PageText], bool, str]:
    try:
        from PIL import Image
    except Exception as exc:
        raise DocumentError("Reading images needs the Pillow package.") from exc
    try:
        image = Image.open(str(path))
    except Exception as exc:
        raise DocumentError(f"Could not open this image: {exc}") from exc
    text, warning = _ocr_image(image)
    return [PageText(number=1, text=text)], bool(text), warning


def extract(
    path: Path | str,
    max_pages: int = 200,
    allow_ocr: bool = False,
) -> DocumentText:
    source = Path(path)
    if not source.exists() or not source.is_file():
        raise DocumentError(f"{source} does not exist.")
    try:
        size = source.stat().st_size
    except OSError as exc:
        raise DocumentError(f"Could not read {source.name}: {exc}") from exc
    if size > MAX_FILE_BYTES:
        raise DocumentError(
            f"{source.name} is larger than 25 MB, so it was not opened."
        )
    suffix = source.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise DocumentError(
            f"I cannot read {suffix or 'this type of file'}. Supported: text, "
            "Markdown, PDF, Word, Excel, PowerPoint and images with OCR."
        )
    title = source.stem or source.name
    ocr_used = False
    warning = ""
    if suffix in TEXT_SUFFIXES:
        text = source.read_text(encoding="utf-8", errors="replace")
        pages = [PageText(number=1, text=text)]
    elif suffix == ".pdf":
        pages, ocr_used, warning = _read_pdf(
            source, max_pages=max_pages, allow_ocr=allow_ocr
        )
    elif suffix == ".docx":
        pages = _read_docx(source)
    elif suffix in {".xlsx", ".xlsm"}:
        pages = _read_xlsx(source)
    elif suffix == ".pptx":
        pages = _read_pptx(source)
    elif suffix in IMAGE_SUFFIXES:
        if not allow_ocr:
            pages = [PageText(number=1, text="")]
        else:
            pages, ocr_used, warning = _read_image(source)
    else:  # pragma: no cover - guarded by SUPPORTED_SUFFIXES
        raise DocumentError(f"I cannot read {suffix} files.")
    if not any(page.text.strip() for page in pages):
        hint = warning or (
            "The document has no selectable text. If it is a scan, install "
            "Tesseract and pypdfium2 for local OCR."
        )
        return DocumentText(
            source,
            title,
            suffix,
            pages,
            ocr_used=ocr_used,
            warning=hint,
        )
    return DocumentText(
        source,
        title,
        suffix,
        pages,
        ocr_used=ocr_used,
        warning=warning,
    )


def extract_text(
    path: Path | str,
    pages: str = "",
    max_pages: int = 200,
    allow_ocr: bool = False,
) -> str:
    document = extract(path, max_pages=max_pages, allow_ocr=allow_ocr)
    selected = parse_pages(pages, document.page_numbers())
    blocks: list[str] = []
    for page in document.pages:
        if page.number not in selected or not page.text.strip():
            continue
        label = f"[Page {page.number}]" if len(document.pages) > 1 else ""
        heading = f"{page.heading}\n" if page.heading else ""
        blocks.append((label + "\n" if label else "") + heading + page.text)
    if not blocks:
        return document.warning or f"{document.title} is empty."
    if document.warning:
        blocks.append(f"(Note: {document.warning})")
    return "\n\n".join(blocks)


def _split_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    cleaned = re.sub(r"[ \t]+", " ", text).strip()
    if not cleaned:
        return []
    if len(cleaned) <= size:
        return [cleaned]
    chunks: list[str] = []
    start = 0
    while start < len(cleaned):
        end = min(len(cleaned), start + size)
        if end < len(cleaned):
            boundary = cleaned.rfind("\n", start + size // 2, end)
            if boundary <= start:
                boundary = cleaned.rfind(" ", start + size // 2, end)
            if boundary > start:
                end = boundary
        chunks.append(cleaned[start:end].strip())
        if end >= len(cleaned):
            break
        start = max(start + 1, end - overlap)
    return [chunk for chunk in chunks if chunk]


def chunk_document(document: DocumentText) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    for page in document.pages:
        for piece in _split_text(page.text):
            chunks.append(
                {
                    "page": page.number,
                    "heading": page.heading,
                    "content": piece,
                }
            )
    return chunks


def index_document(store: Any, path: Path | str, allow_ocr: bool = False) -> dict[str, Any]:
    """Extract one file and store its searchable pages."""
    source = Path(path)
    document = extract(source, allow_ocr=allow_ocr)
    chunks = chunk_document(document)
    total = 0
    kept: list[dict[str, Any]] = []
    for chunk in chunks:
        if total >= MAX_INDEX_CHARS:
            break
        content = str(chunk["content"])
        remaining = MAX_INDEX_CHARS - total
        if len(content) > remaining:
            content = content[:remaining]
        total += len(content)
        kept.append({**chunk, "content": content})
    try:
        stat = source.stat()
    except OSError:
        stat = None
    document_id = store.replace_document(
        str(source),
        document.title,
        document.suffix,
        document.page_count,
        int(stat.st_size) if stat else 0,
        datetime.fromtimestamp(stat.st_mtime).replace(microsecond=0).isoformat()
        if stat
        else "",
        kept,
    )
    return {
        "id": document_id,
        "path": str(source),
        "title": document.title,
        "pages": document.page_count,
        "chunks": len(kept),
        "ocr_used": document.ocr_used,
        "warning": document.warning,
    }


def summarise_extract(document: DocumentText, page: str = "") -> str:
    """A short factual preview, not a model answer."""
    selected = parse_pages(page, document.page_numbers())
    lines = [
        f"{document.title} · {document.page_count} page(s)",
    ]
    for entry in document.pages:
        if entry.number not in selected or not entry.text.strip():
            continue
        text = re.sub(r"\s+", " ", entry.text)
        lines.append(f"Page {entry.number}: {text[:240]}")
    if document.warning:
        lines.append(f"Note: {document.warning}")
    return "\n".join(lines)
