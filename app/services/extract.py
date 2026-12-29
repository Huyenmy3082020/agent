from __future__ import annotations

import io
import subprocess
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import docx
import pypdf
import pypdfium2
from docx.table import Table

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md"}

OCR_DPI = 300
OCR_MAX_SIDE = 5000  # pixels; keeps oversized pages from exhausting memory
OCR_PAGE_TIMEOUT = 120  # seconds


class ExtractionError(Exception):
    """The file cannot be processed; the message is shown to the user."""


@dataclass(frozen=True)
class Section:
    text: str
    locator: dict[str, Any] = field(default_factory=dict)


def extract_sections(path: Path) -> list[Section]:
    """Read a file into text sections. PDF pages stay separate so sources can name a page."""
    extension = path.suffix.lower()
    try:
        if extension == ".pdf":
            sections = list(_read_pdf(path))
        elif extension == ".docx":
            sections = [Section(_read_docx(path))]
        elif extension in {".txt", ".md"}:
            sections = [Section(_decode(path.read_bytes()))]
        else:
            raise ExtractionError(f"Không hỗ trợ định dạng {extension}.")
    except ExtractionError:
        raise
    except Exception as error:
        raise ExtractionError(
            "Không đọc được file. File có thể bị hỏng hoặc có mật khẩu."
        ) from error

    sections = [Section(_clean(section.text), section.locator) for section in sections]
    sections = [section for section in sections if section.text]
    if not sections:
        raise ExtractionError("Không tìm thấy chữ trong file, kể cả khi nhận dạng ảnh.")
    return sections


def _read_pdf(path: Path) -> Iterator[Section]:
    for number, page in enumerate(pypdf.PdfReader(path).pages, start=1):
        text = page.extract_text()
        if not _clean(text):  # a scanned page is only a picture
            text = _ocr_page(path, number)
        yield Section(text, {"page": number})


def _ocr_page(path: Path, number: int) -> str:
    """Recognise the text of one PDF page with Tesseract, on this machine."""
    with pypdfium2.PdfDocument(path) as pdf:
        page = pdf[number - 1]
        scale = min(OCR_DPI / 72, OCR_MAX_SIDE / max(page.get_size()))
        image = io.BytesIO()
        page.render(scale=scale, grayscale=True).to_pil().save(image, "PNG")
    try:
        result = subprocess.run(
            ["tesseract", "stdin", "stdout", "-l", "vie+eng"],
            input=image.getvalue(),
            capture_output=True,
            check=True,
            timeout=OCR_PAGE_TIMEOUT,
        )
    except FileNotFoundError as error:
        raise ExtractionError("File scan cần Tesseract OCR, nhưng máy chủ chưa cài.") from error
    except subprocess.TimeoutExpired as error:
        raise ExtractionError(f"Nhận dạng chữ ở trang {number} mất quá nhiều thời gian.") from error
    return result.stdout.decode("utf-8")


def _read_docx(path: Path) -> str:
    parts: list[str] = []
    for block in docx.Document(str(path)).iter_inner_content():
        if isinstance(block, Table):
            parts.extend(" | ".join(cell.text for cell in row.cells) for row in block.rows)
        else:
            parts.append(block.text)
    return "\n".join(parts)


def _decode(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ExtractionError("File chữ phải dùng bảng mã UTF-8.") from error


def _clean(text: str) -> str:
    # NFC makes composed and decomposed Vietnamese match; PostgreSQL rejects NUL characters.
    return unicodedata.normalize("NFC", text.replace("\x00", "")).strip()
