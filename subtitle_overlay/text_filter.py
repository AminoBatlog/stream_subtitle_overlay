from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class FilterResult:
    text: str
    matches: int


def normalize_words(words: list[str]) -> list[str]:
    seen: set[str] = set()
    normalized: list[str] = []
    for word in words:
        value = word.strip()
        if not value:
            continue
        key = value.casefold()
        if key in seen:
            continue
        seen.add(key)
        normalized.append(value)
    return normalized


def _is_ascii_word(word: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9_]+", word))


def _overlaps(start: int, end: int, ranges: list[tuple[int, int]]) -> bool:
    return any(start < existing_end and end > existing_start for existing_start, existing_end in ranges)


def mask_sensitive_text(text: str, words: list[str], enabled: bool = True) -> FilterResult:
    if not enabled or not text:
        return FilterResult(text=text, matches=0)

    ranges: list[tuple[int, int]] = []
    for word in sorted(normalize_words(words), key=len, reverse=True):
        if _is_ascii_word(word):
            pattern = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(word)}(?![A-Za-z0-9_])", re.IGNORECASE)
        else:
            pattern = re.compile(re.escape(word), re.IGNORECASE)

        for match in pattern.finditer(text):
            start, end = match.span()
            if start == end or _overlaps(start, end, ranges):
                continue
            ranges.append((start, end))

    if not ranges:
        return FilterResult(text=text, matches=0)

    chars = list(text)
    for start, end in ranges:
        chars[start:end] = "*" * (end - start)
    return FilterResult(text="".join(chars), matches=len(ranges))
