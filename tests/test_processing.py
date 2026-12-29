import re
import shutil
from pathlib import Path

import docx
import pytest
from PIL import Image, ImageDraw, ImageFont

from app.services import extract
from app.services.chunking import chunk_sections, split_text
from app.services.extract import ExtractionError, Section, extract_sections


def word_offsets(text: str) -> list[tuple[int, int]]:
    return [match.span() for match in re.finditer(r"\S+", text)]


def test_every_word_is_kept_and_chunks_respect_the_limit() -> None:
    text = " ".join(f"w{number}" for number in range(100))

    chunks = split_text(text, word_offsets(text), size=20, overlap=5)

    assert all(count <= 20 for _, count in chunks)
    assert {word for piece, _ in chunks for word in piece.split()} == set(text.split())
    assert chunks[0][0].split()[-5:] == chunks[1][0].split()[:5]


def test_chunks_end_at_a_sentence_when_possible() -> None:
    text = "một hai ba bốn năm sáu bảy. tám chín mười mười-một mười-hai"

    chunks = split_text(text, word_offsets(text), size=10, overlap=0)

    assert chunks[0] == ("một hai ba bốn năm sáu bảy.", 7)


@pytest.mark.parametrize("overlap", [0, 3, 9])
def test_splitting_always_terminates(overlap: int) -> None:
    text = "a. b. c. d. e. f. g. h. i. j. k. l. m. n. o. p. q. r. s. t."

    chunks = split_text(text, word_offsets(text), size=10, overlap=overlap)

    assert chunks[-1][0].endswith("t.")


def test_chunks_keep_their_page() -> None:
    sections = [Section("trang đầu", {"page": 1}), Section("trang sau", {"page": 2})]

    chunks = chunk_sections(sections, word_offsets, size=10, overlap=0)

    assert [chunk.locator for chunk in chunks] == [{"page": 1}, {"page": 2}]


def test_docx_text_and_tables_are_read(tmp_path: Path) -> None:
    document = docx.Document()
    document.add_paragraph("Quy định nghỉ phép")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Số ngày", "12"
    document.save(str(tmp_path / "a.docx"))

    assert extract_sections(tmp_path / "a.docx") == [Section("Quy định nghỉ phép\nSố ngày | 12")]


def test_text_is_normalised(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_bytes("\ufeffTie\u0302\u0301ng Vie\u0323\u0302t\x00".encode())

    assert extract_sections(tmp_path / "a.txt") == [Section("Tiếng Việt")]


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("a.pdf", b"not a pdf"),
        ("a.docx", b"not a docx"),
        ("a.txt", b"\xff\x00\xe1"),
        ("a.md", b" "),
    ],
)
def test_unreadable_files_raise_a_clear_error(tmp_path: Path, name: str, data: bytes) -> None:
    (tmp_path / name).write_bytes(data)

    with pytest.raises(ExtractionError):
        extract_sections(tmp_path / name)


def scanned_pdf(path: Path, text: str) -> Path:
    page = Image.new("L", (1240, 600), "white")
    ImageDraw.Draw(page).text((100, 200), text, fill="black", font=ImageFont.load_default(60))
    page.save(path, "PDF", resolution=150)
    return path


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract is not installed")
def test_scanned_pdf_is_read_with_ocr(tmp_path: Path) -> None:
    [section] = extract_sections(scanned_pdf(tmp_path / "scan.pdf", "Holiday bonus 300 USD"))

    assert section == Section("Holiday bonus 300 USD", {"page": 1})


def test_scanned_pdf_without_tesseract_gives_a_clear_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def missing(*args: object, **kwargs: object) -> None:
        raise FileNotFoundError("tesseract")

    monkeypatch.setattr(extract.subprocess, "run", missing)

    with pytest.raises(ExtractionError, match="Tesseract"):
        extract_sections(scanned_pdf(tmp_path / "scan.pdf", "text"))


def test_blank_scan_is_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(extract, "_ocr_page", lambda path, number: " \n\f")

    with pytest.raises(ExtractionError, match="Không tìm thấy chữ"):
        extract_sections(scanned_pdf(tmp_path / "scan.pdf", ""))
