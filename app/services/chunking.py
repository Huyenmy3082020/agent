from __future__ import annotations

from bisect import bisect_left
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.services.extract import Section

Offsets = list[tuple[int, int]]
SEPARATORS = ("\n\n", "\n", ". ", "? ", "! ", "; ")


@dataclass(frozen=True)
class Chunk:
    text: str
    token_count: int
    locator: dict[str, Any]


def chunk_sections(
    sections: list[Section], token_offsets: Callable[[str], Offsets], size: int, overlap: int
) -> list[Chunk]:
    return [
        Chunk(text, count, section.locator)
        for section in sections
        for text, count in split_text(section.text, token_offsets(section.text), size, overlap)
    ]


def split_text(text: str, offsets: Offsets, size: int, overlap: int) -> list[tuple[str, int]]:
    """Cut text into windows of at most `size` tokens, ending at a natural break if there is one."""
    chunks: list[tuple[str, int]] = []
    starts = [begin for begin, _ in offsets]
    start = 0
    while start < len(offsets):
        end = min(start + size, len(offsets))
        if end < len(offsets):
            end = _natural_end(text, offsets, starts, start, end)
        piece = text[offsets[start][0] : offsets[end - 1][1]].strip()
        if piece:
            chunks.append((piece, end - start))
        if end == len(offsets):
            break
        start = _word_start(text, starts, max(end - overlap, start + 1), end)
    return chunks


def _natural_end(text: str, offsets: Offsets, starts: list[int], start: int, end: int) -> int:
    middle = start + (end - start) // 2
    low, high = offsets[middle][0], offsets[end - 1][1]
    for separator in SEPARATORS:
        position = text.rfind(separator, low, high)
        if position >= 0:
            return max(bisect_left(starts, position + len(separator), middle, end), start + 1)
    return end


def _word_start(text: str, starts: list[int], start: int, end: int) -> int:
    """Move forward to a word boundary so the overlap does not begin inside a word."""
    for index in range(start, end):
        position = starts[index]
        if position == 0 or text[position].isspace() or text[position - 1].isspace():
            return index
    return end
