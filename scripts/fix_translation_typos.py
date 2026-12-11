#!/usr/bin/env python3
"""
Scan translation files under local-files/ and fix known typos via string replacement.

Canonical English form for 赤崎こころ (Kokoro) in most text: "Akazaki Kokoro"
(family name first, surname spelled Akazaki with a "z").

Japanese source sometimes uses こころ (nickname) plus 赤崎こころ (full name), e.g.
"wonderful day for こころ 赤崎こころ". A common bad translation duplicates the given
name: "wonderful day for Kokoro Kokoro Akazaki". The intended English is nickname +
full name in given-first form: "wonderful day for Kokoro Akazaki Kokoro" — not
family-first "Akazaki Kokoro". Later rules must not rewrite "Kokoro Akazaki" inside
that triple phrase.

By default this script only reports what would change (dry run). Pass --apply to write
files in place.

Usage:
    python scripts/fix_translation_typos.py
    python scripts/fix_translation_typos.py --apply
    python scripts/fix_translation_typos.py --path local-files/masterTrans
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from re import Pattern

# Incorrect substring -> correct substring. Longer keys should be listed first so that
# overlapping phrases are handled correctly (the scanner also sorts by length at runtime).
TYPO_CORRECTIONS: dict[str, str] = {
    # JP こころ + 赤崎こころ (nickname + full name)
    "wonderful day for Kokoro Kokoro Akazaki": "wonderful day for Kokoro Akazaki Kokoro",
    "[__split__]wonderful day for Kokoro Kokoro Akazaki": (
        "[__split__]wonderful day for Kokoro Akazaki Kokoro"
    ),
    "Birthday Travel・Kokoro Kokoro Akazaki": "Birthday Travel・Kokoro Akazaki Kokoro",
    "[__split__]Birthday Travel・Kokoro Kokoro Akazaki": (
        "[__split__]Birthday Travel・Kokoro Akazaki Kokoro"
    ),
    "Kokoro Kokoro Akazaki": "Kokoro Akazaki Kokoro",
    "Kokoro Kokoro Akasaki": "Kokoro Akazaki Kokoro",
    # Repair artifact if "Kokoro Akazaki" inside the triple was family-first normalized
    "wonderful day for Akazaki Kokoro Kokoro": "wonderful day for Kokoro Akazaki Kokoro",
    "[__split__]wonderful day for Akazaki Kokoro Kokoro": (
        "[__split__]wonderful day for Kokoro Akazaki Kokoro"
    ),
    "Birthday Travel・Akazaki Kokoro Kokoro": "Birthday Travel・Kokoro Akazaki Kokoro",
    "[__split__]Birthday Travel・Akazaki Kokoro Kokoro": (
        "[__split__]Birthday Travel・Kokoro Akazaki Kokoro"
    ),
    "Akazaki Kokoro Kokoro": "Kokoro Akazaki Kokoro",
    # Given-first (wrong order), with or without honorific
    "Kokoro Akasaki-chan": "Akazaki Kokoro-chan",
    "Kokoro Akazaki-chan": "Akazaki Kokoro-chan",
    "Kokoro Akasaki": "Akazaki Kokoro",
    # Family-first, wrong spelling
    "Akasaki Kokoro": "Akazaki Kokoro",
    # Bare surname typo (run after full-name rules; catches remaining "Akasaki")
    "Akasaki": "Akazaki",
}

# Applied after TYPO_CORRECTIONS. Negative lookahead skips "Kokoro Akazaki Kokoro".
REGEX_TYPO_CORRECTIONS: dict[str, tuple[Pattern[str], str]] = {
    "Kokoro Akazaki": (re.compile(r"Kokoro Akazaki(?! Kokoro)"), "Akazaki Kokoro"),
}

TEXT_EXTENSIONS = {".txt", ".json", ".md", ".csv", ".xml", ".yaml", ".yml"}
DEFAULT_SCAN_ROOT = Path(__file__).resolve().parent.parent / "local-files"


def ordered_corrections(corrections: dict[str, str]) -> list[tuple[str, str]]:
    return sorted(corrections.items(), key=lambda item: len(item[0]), reverse=True)


def correction_target(label: str) -> str:
    if label in TYPO_CORRECTIONS:
        return TYPO_CORRECTIONS[label]
    if label in REGEX_TYPO_CORRECTIONS:
        return REGEX_TYPO_CORRECTIONS[label][1]
    return "?"


def apply_corrections(text: str) -> tuple[str, dict[str, int]]:
    """Return updated text and per-replacement hit counts."""
    counts: dict[str, int] = {}

    for wrong, right in ordered_corrections(TYPO_CORRECTIONS):
        if wrong not in text:
            continue
        n = text.count(wrong)
        if n:
            counts[wrong] = counts.get(wrong, 0) + n
            text = text.replace(wrong, right)

    for label, (pattern, right) in REGEX_TYPO_CORRECTIONS.items():
        text, n = pattern.subn(right, text)
        if n:
            counts[label] = counts.get(label, 0) + n

    return text, counts


def iter_text_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if path.suffix.lower() not in TEXT_EXTENSIONS:
            continue
        files.append(path)
    return sorted(files)


def process_file(
    path: Path,
    *,
    apply: bool,
) -> dict[str, int] | None:
    try:
        original = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        print(f"skip (not utf-8): {path}", file=sys.stderr)
        return None

    updated, counts = apply_corrections(original)
    if not counts:
        return None

    if apply:
        path.write_text(updated, encoding="utf-8")

    return counts


def merge_counts(total: dict[str, int], file_counts: dict[str, int]) -> None:
    for key, value in file_counts.items():
        total[key] = total.get(key, 0) + value


def main() -> int:
    parser = argparse.ArgumentParser(description="Fix known typos under local-files/.")
    parser.add_argument(
        "--path",
        type=Path,
        default=DEFAULT_SCAN_ROOT,
        help=f"Directory to scan (default: {DEFAULT_SCAN_ROOT})",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write changes to disk (default: dry run, report only)",
    )
    args = parser.parse_args()

    scan_root = args.path.resolve()
    if not scan_root.is_dir():
        print(f"error: not a directory: {scan_root}", file=sys.stderr)
        return 1

    mode = "APPLY" if args.apply else "DRY RUN"
    print(f"[{mode}] Scanning {scan_root}")

    total_counts: dict[str, int] = {}
    changed_files = 0

    for file_path in iter_text_files(scan_root):
        rel = file_path.relative_to(scan_root)
        counts = process_file(file_path, apply=args.apply)
        if not counts:
            continue
        changed_files += 1
        merge_counts(total_counts, counts)
        summary = ", ".join(f"{k!r} x{v}" for k, v in sorted(counts.items()))
        print(f"  {rel}: {summary}")

    if changed_files == 0:
        print("No matches found.")
        return 0

    print()
    print(f"Files affected: {changed_files}")
    print("Replacement totals:")
    for wrong in sorted(total_counts, key=lambda k: (-len(k), k)):
        print(f"  {wrong!r} -> {correction_target(wrong)!r}: {total_counts[wrong]}")

    if not args.apply:
        print()
        print("Dry run only. Re-run with --apply to write changes.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())