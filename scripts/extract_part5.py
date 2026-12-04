#!/usr/bin/env python3
"""Extract and generate the Harrison's Part 5 infectious diseases site."""
from __future__ import annotations

import argparse
import html
import json
import math
import os
import random
import re
import sys
from collections import Counter, OrderedDict
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ROOT.parent
TOOLS = REPO_ROOT / ".tools"
if TOOLS.exists():
    sys.path.insert(0, str(TOOLS))

try:
    import fitz  # PyMuPDF
except ImportError as exc:  # pragma: no cover - environment guard
    raise SystemExit("PyMuPDF is required. Install with: python3 -m pip install --target .tools pymupdf pillow") from exc

try:
    from PIL import Image
except ImportError as exc:  # pragma: no cover - environment guard
    raise SystemExit("Pillow is required. Install with: python3 -m pip install --target .tools pillow") from exc

SOURCE_DIR = REPO_ROOT / "references" / "Harrisons 22e Parts - Compressed"
PART_FILES = [
    ("a", SOURCE_DIR / "Part 05a - Infectious Diseases - Chapters 124-171.pdf"),
    ("b", SOURCE_DIR / "Part 05b - Infectious Diseases - Chapters 172-208.pdf"),
    ("c", SOURCE_DIR / "Part 05c - Infectious Diseases - Chapters 209-242.pdf"),
]
DATA_DIR = ROOT / "data"
FIGURE_DIR = ROOT / "assets" / "figures"
CHAPTER_DIR = ROOT / "chapter"

GENERIC_HEADINGS = {
    "DEFINITION", "EPIDEMIOLOGY", "PATHOPHYSIOLOGY", "ETIOLOGY", "CLINICAL FEATURES",
    "DIAGNOSIS", "TREATMENT", "PREVENTION", "PROGNOSIS", "COMPLICATIONS", "FURTHER READING",
    "KEY POINTS", "PRACTICE", "GLOBAL CONSIDERATIONS", "OVERVIEW", "INTRODUCTION",
}
HEADING_RE = re.compile(r"^(?:■\s*)?([A-Z][A-Z0-9’'()/&.,:+\- ]{2,85})$")

HYPHEN_SUFFIXES = {
    "associated", "borne", "mediated", "dependent", "related", "induced", "specific",
    "negative", "positive", "resistant", "susceptible", "like", "type", "onset", "based",
    "driven", "wide", "term", "free", "safe", "threatening", "limiting", "seeking",
    "producing", "forming", "cell", "and", "or", "care", "drug", "dose", "year", "day",
    "week", "month", "old", "fold", "stage", "line", "setting", "acquired", "preventable",
}
HYPHEN_PREFIXES = {
    "multi", "non", "anti", "pre", "post", "co", "re", "self", "well", "high", "low",
    "long", "short", "health", "hospital", "community", "ventilator", "arthropod", "rodent",
    "gram", "acid", "immune", "case", "cross", "counter", "inter", "intra", "extra", "sub",
}


def preserve_hyphen(left: str, right: str) -> bool:
    left_word = re.sub(r"[^\w’'-].*$", "", left).lower().strip("-")
    right_word = re.sub(r"[^a-z].*$", "", right).lower().strip("-")
    return right_word in HYPHEN_SUFFIXES or left_word in HYPHEN_PREFIXES


def dehyphenate(text: str) -> str:
    """Join PDF line-break hyphenation while preserving common compound terms."""
    text = text.replace("\u00ad", "")

    def replace(match: re.Match[str]) -> str:
        left, right = match.group(1), match.group(2)
        return f"{left}-{right}" if preserve_hyphen(left, right) else f"{left}{right}"

    text = re.sub(r"(\b[\w’']+)-\s*\n\s*([a-z][\w’']*)", replace, text)
    text = re.sub(r"(\b[\w’']+)-\s+([a-z][\w’']*)", replace, text)
    return text


def normalize_space(text: str) -> str:
    text = dehyphenate(text)
    text = text.replace("\u00a0", " ").replace("\u2002", " ").replace("\u2003", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\s*\n\s*", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def is_heading(line: str, size: float | None = None, font: str = "") -> bool:
    candidate = line.strip()
    if not candidate:
        return False
    if candidate.startswith("■"):
        candidate = candidate.lstrip("■").strip()
    if len(candidate) < 3 or len(candidate) > 90:
        return False
    if candidate.endswith((".", "?", "!")):
        return False
    letters = [c for c in candidate if c.isalpha()]
    if len(letters) < 3:
        return False
    uppercase_ratio = sum(c.isupper() for c in letters) / len(letters)
    if uppercase_ratio < 0.84:
        return False
    if len(candidate.split()) > 12:
        return False
    if size is not None and size < 9.2:
        return False
    if size is not None and size < 9.8 and "bold" not in font.lower():
        return False
    if HEADING_RE.match(candidate):
        return True
    return candidate.isupper()


def split_leading_heading(text: str, size: float | None = None, font: str = "") -> tuple[str | None, str]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return None, ""
    first = lines[0]
    if is_heading(first, size=size, font=font):
        return first.lstrip("■").strip(), "\n".join(lines[1:]).strip()
    return None, text.strip()


def remove_running_chrome(lines: Iterable[str], chapter_number: int, chapter_title: str) -> list[str]:
    """Remove the page furniture common to Harrison's two-column PDFs."""
    cleaned: list[str] = []
    title_key = re.sub(r"\W+", "", chapter_title.lower())
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        compact = re.sub(r"\s+", "", line)
        if re.fullmatch(r"\d{1,4}", compact):
            continue
        if re.fullmatch(rf"(?:PART5)?InfectiousDiseases", compact, re.I):
            continue
        if compact.upper() in {"PART5", "INFECTIOUSDISEASES"}:
            continue
        if re.fullmatch(rf"\d*CHAPTER{chapter_number}", compact, re.I):
            continue
        if re.fullmatch(rf"{chapter_number}\d*", compact):
            continue
        if re.fullmatch(rf"\d*{chapter_number}", compact):
            continue
        if compact.lower() == title_key:
            continue
        if re.search(rf"^\d{{3,4}}CHAPTER{chapter_number}$", compact, re.I):
            continue
        if "PART5InfectiousDiseases" in compact:
            continue
        cleaned.append(line)
    return cleaned


def clean_section_title(title: str) -> str:
    return re.sub(r"^SECTION\s+\d+\s+", "", title.strip(), flags=re.I)


def parse_toc_title(title: str) -> tuple[int, str] | None:
    match = re.match(r"^(\d{3})\s+(.+)$", title.strip())
    if not match:
        return None
    return int(match.group(1)), match.group(2).strip()


def slugify(value: str) -> str:
    value = value.lower().replace("&", " and ")
    value = re.sub(r"[^a-z0-9]+", "-", value)
    return value.strip("-")


def chapter_filename(number: int, title: str) -> str:
    return f"{number}-{slugify(title)}.html"


def build_quiz(chapter: dict[str, Any], sections: list[dict[str, Any]], chapters: list[dict[str, Any]]) -> list[dict[str, Any]]:
    section_by_number = {s["number"]: s["title"] for s in sections}
    correct_section = section_by_number[chapter["section_number"]]
    wrong_sections = [s["title"] for s in sections if s["title"] != correct_section]
    rng = random.Random(chapter["number"])
    rng.shuffle(wrong_sections)
    q1_options = [correct_section] + wrong_sections[:3]
    rng.shuffle(q1_options)

    same_section = [c for c in chapters if c["section_number"] == chapter["section_number"] and c["number"] != chapter["number"]]
    distractors = [c["number"] for c in same_section[:3]]
    if len(distractors) < 3:
        distractors += [c["number"] for c in chapters if c["number"] not in distractors and c["number"] != chapter["number"]][: 3 - len(distractors)]
    q2_options = [chapter["number"]] + distractors[:3]
    rng.shuffle(q2_options)

    all_other_headings = {h for c in chapters if c["number"] != chapter["number"] for h in c.get("headings", [])}
    own_unique = [h for h in chapter.get("headings", []) if h not in all_other_headings and h not in GENERIC_HEADINGS]
    own_heading = own_unique[0] if own_unique else (chapter.get("headings") or ["CLINICAL FEATURES"])[0]
    wrong_headings = [h for h in sorted(all_other_headings) if h not in chapter.get("headings", [])]
    rng.shuffle(wrong_headings)
    q3_options = [own_heading] + wrong_headings[:3]
    rng.shuffle(q3_options)

    return [
        {
            "prompt": f"Which Part 5 section contains Chapter {chapter['number']} — {chapter['title']}?",
            "correct": correct_section,
            "options": q1_options,
            "explanation": f"Chapter {chapter['number']} belongs to “{correct_section}”.",
        },
        {
            "prompt": f"Which chapter number belongs to “{chapter['title']}”?",
            "correct": str(chapter["number"]),
            "options": [str(x) for x in q2_options],
            "explanation": f"The outline lists “{chapter['title']}” as Chapter {chapter['number']}.",
        },
        {
            "prompt": f"Which heading appears in Chapter {chapter['number']}?",
            "correct": own_heading,
            "options": q3_options,
            "explanation": f"“{own_heading}” is one of this chapter’s extracted headings.",
        },
    ]


def assert_dataset_complete(data: dict[str, Any], minimum_chapters: int = 119, minimum_body_chars: int = 1000) -> None:
    chapters = data.get("chapters", [])
    sections = data.get("sections", [])
    if len(chapters) < minimum_chapters:
        raise ValueError(f"Expected at least {minimum_chapters} chapters, got {len(chapters)}")
    if not sections:
        raise ValueError("No sections were extracted")
    numbers = [c.get("number") for c in chapters]
    if len(numbers) != len(set(numbers)):
        raise ValueError("Duplicate chapter numbers detected")
    for chapter in chapters:
        body = chapter.get("body", "")
        if len(body) < minimum_body_chars:
            raise ValueError(f"Chapter {chapter.get('number')} has only {len(body)} body characters")
        if not chapter.get("title"):
            raise ValueError(f"Chapter {chapter.get('number')} is missing a title")




def compact_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.lower())


def looks_like_author_block(text: str, size: float | None = None, font: str = "") -> bool:
    text = normalize_space(text)
    if not text or len(text) > 420:
        return False
    if size is not None and size > 10.8:
        return False
    if text.startswith(("—", "–", "“", "\"", "‘")):
        return False
    lowered = text.lower()
    if any(marker in lowered for marker in (" is ", " are ", " was ", " were ", ", which ", " caused by ", " table ", " figure ")):
        return False
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) > 5:
        return False
    if any(is_heading(line, size=size, font=font) for line in lines):
        return False
    if re.search(r"[.!?]\s+[a-z]", text):
        return False
    names = re.findall(r"\b[A-Z][\w’'\-]+(?:\s+[A-Z]\.)?\s+[A-Z][\w’'\-]+", text)
    return len(names) >= 1


def clean_author_text(text: str, chapter_number: int) -> str:
    text = normalize_space(text)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    lines = [line for line in lines if not re.fullmatch(rf"{chapter_number}", line)]
    text = " ".join(lines)
    text = re.sub(rf"\s+{chapter_number}\s*$", "", text)
    text = re.sub(r"\s+", " ", text).strip(" ,;")
    return text


def page_text_blocks(page: "fitz.Page") -> list[dict[str, Any]]:
    width = page.rect.width
    blocks: list[dict[str, Any]] = []
    for raw in page.get_text("dict")["blocks"]:
        if raw.get("type") != 0:
            continue
        x0, y0, x1, y1 = raw["bbox"]
        if x0 > width - 42 and (x1 - x0) < 52:
            continue
        if x1 < 42 and (y1 - y0) > 28:
            continue
        line_texts: list[str] = []
        first_size = None
        first_font = ""
        for line in raw.get("lines", []):
            pieces = [span.get("text", "") for span in line.get("spans", [])]
            line_text = "".join(pieces).strip()
            if not line_text:
                continue
            line_texts.append(line_text)
            if first_size is None:
                for span in line.get("spans", []):
                    if span.get("text", "").strip():
                        first_size = float(span.get("size", 0))
                        first_font = span.get("font", "")
                        break
        text = normalize_space("\n".join(line_texts))
        if not text:
            continue
        compact = re.sub(r"\s+", "", text)
        if compact.upper() in {"PART5", "INFECTIOUSDISEASES", "PART5INFECTIOUSDISEASES"}:
            continue
        if re.fullmatch(r"\d{1,4}", compact):
            continue
        center = (x0 + x1) / 2
        column = 0 if center < width * 0.52 else 1
        blocks.append({
            "x0": x0, "y0": y0, "x1": x1, "y1": y1,
            "text": text, "column": column,
            "first_size": first_size, "first_font": first_font,
        })
    blocks.sort(key=lambda b: (b["column"], b["y0"], b["x0"]))
    return blocks


def find_title_block(blocks: list[dict[str, Any]], title: str) -> int:
    needle = compact_key(title)
    needle_no_the = re.sub(r"^the", "", needle)
    matches = []
    for index, block in enumerate(blocks):
        compact = compact_key(block["text"])
        compact_no_the = re.sub(r"^the", "", compact)
        exact = compact == needle or compact_no_the == needle_no_the
        title_sized = (block.get("first_size") or 0) >= 13.5 and (
            compact.startswith(needle) or needle.startswith(compact) or
            compact_no_the.startswith(needle_no_the) or needle_no_the.startswith(compact_no_the)
        )
        if exact or title_sized:
            matches.append(index)
    return matches[-1] if matches else 0


def extract_caption_records(page: "fitz.Page", kind: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    blocks = page_text_blocks(page)
    pattern = re.compile(rf"^(?:■\s*)*{kind}\s+(\d+[-–]\d+)", re.I)
    for index, block in enumerate(blocks):
        match = pattern.search(block["text"])
        if not match:
            continue
        number = match.group(1).replace("–", "-")
        if number in seen:
            continue
        seen.add(number)
        caption_parts = [block["text"]]
        for following in blocks[index + 1:index + 3]:
            if following["column"] != block["column"]:
                break
            if re.match(r"(FIGURE|TABLE)\s+\d+[-–]\d+", following["text"], re.I):
                break
            if is_heading(following["text"].splitlines()[0]):
                break
            caption_parts.append(following["text"])
            if len(" ".join(caption_parts)) > 700:
                break
        caption = normalize_space(" ".join(caption_parts))
        caption = re.sub(r"\s+", " ", caption)
        records.append({
            "number": number,
            "kind": kind.lower(),
            "caption": caption[:900],
            "page": page.number + 1,
        })
    return records


def collect_chapters() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    raw_chapters: list[dict[str, Any]] = []
    sections_by_title: OrderedDict[str, dict[str, Any]] = OrderedDict()
    for part_code, pdf_path in PART_FILES:
        if not pdf_path.exists():
            raise FileNotFoundError(pdf_path)
        document = fitz.open(str(pdf_path))
        toc = document.get_toc(simple=True)
        current_section: dict[str, Any] | None = None
        part_chapters: list[dict[str, Any]] = []
        for level, title, page_number in toc:
            title = title.strip()
            if level == 1:
                display_title = clean_section_title(title)
                if display_title not in sections_by_title:
                    sections_by_title[display_title] = {
                        "number": len(sections_by_title) + 1,
                        "title": display_title,
                        "chapters": [],
                    }
                current_section = sections_by_title[display_title]
            elif level == 2 and current_section is not None:
                parsed = parse_toc_title(title)
                if not parsed:
                    continue
                number, chapter_title = parsed
                chapter = {
                    "number": number,
                    "title": chapter_title,
                    "section_number": current_section["number"],
                    "section_title": current_section["title"],
                    "part": part_code,
                    "pdf": pdf_path.name,
                    "start_page": int(page_number),
                    "end_page": len(document),
                }
                raw_chapters.append(chapter)
                part_chapters.append(chapter)
                current_section["chapters"].append(number)
        # End each chapter at the next chapter/section start in this part.
        for index, chapter in enumerate(part_chapters):
            next_start = part_chapters[index + 1]["start_page"] if index + 1 < len(part_chapters) else len(document) + 1
            chapter["end_page"] = next_start - 1
        document.close()

    raw_chapters.sort(key=lambda c: c["number"])
    sections = list(sections_by_title.values())
    return sections, raw_chapters


def paragraph_should_continue(previous: str, incoming: str) -> bool:
    if not previous:
        return False
    if incoming[:1].islower():
        return True
    if previous.endswith((",", ";", ":", "(", "/", "–", "—")):
        return True
    if not re.search(r"[.!?][”’\")]?\s*$", previous):
        return True
    return False


def add_paragraph(section: dict[str, Any], text: str, kind: str = "body", page: int | None = None) -> None:
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return
    paragraphs: list[dict[str, Any]] = section.setdefault("paragraphs", [])
    if kind == "body" and paragraphs and paragraphs[-1].get("kind") == "body" and paragraph_should_continue(paragraphs[-1]["text"], text):
        previous = paragraphs[-1]["text"]
        if previous.endswith("-") and text[:1].islower():
            left_word = previous[:-1].rsplit(" ", 1)[-1]
            right_word = text.split(" ", 1)[0]
            if preserve_hyphen(left_word, right_word):
                paragraphs[-1]["text"] = f"{previous}{text}".strip()
            else:
                paragraphs[-1]["text"] = f"{previous[:-1]}{text}".strip()
        else:
            paragraphs[-1]["text"] = f"{previous} {text}".strip()
        if page is not None:
            paragraphs[-1]["page_end"] = page
        return
    paragraphs.append({"kind": kind, "text": text, "page": page, "page_end": page})


def process_chapter(document: "fitz.Document", chapter: dict[str, Any]) -> dict[str, Any]:
    sections: list[dict[str, Any]] = [{"heading": "Chapter opening", "paragraphs": []}]
    current_section = sections[0]
    authors = ""
    first_page = True
    body_chars = 0
    figure_records: list[dict[str, Any]] = []
    table_records: list[dict[str, Any]] = []
    plate_records: list[dict[str, Any]] = []

    for page_index in range(chapter["start_page"] - 1, chapter["end_page"]):
        page = document[page_index]
        blocks = page_text_blocks(page)
        title_index = find_title_block(blocks, chapter["title"]) if first_page else -1
        if first_page:
            # Some chapters set the author line a few points above the title, so inspect the local cluster first.
            nearby_start = max(0, title_index - 4)
            nearby_end = min(len(blocks), title_index + 5)
            for nearby in blocks[nearby_start:nearby_end]:
                if nearby is blocks[title_index]:
                    continue
                if abs(nearby["y0"] - blocks[title_index]["y0"]) > 75:
                    continue
                if nearby["column"] != blocks[title_index]["column"]:
                    continue
                if looks_like_author_block(nearby["text"], size=nearby.get("first_size"), font=nearby.get("first_font", "")):
                    authors = clean_author_text(nearby["text"], chapter["number"])
                    break
            blocks = blocks[title_index + 1:]
            # Pick up an author line immediately after the title.
            while blocks:
                candidate = normalize_space(blocks[0]["text"])
                if looks_like_author_block(candidate, size=blocks[0].get("first_size"), font=blocks[0].get("first_font", "")):
                    authors = clean_author_text(candidate, chapter["number"])
                    blocks = blocks[1:]
                    break
                if is_heading(candidate.splitlines()[0]) or len(candidate) > 260:
                    break
                blocks = blocks[1:]
            first_page = False

        figures = extract_caption_records(page, "FIGURE")
        tables = extract_caption_records(page, "TABLE")
        if figures or tables:
            plate_records.append({
                "page": page_index + 1,
                "part": chapter["part"],
                "asset": f"assets/plates/part-{chapter['part']}-page-{page_index + 1:04d}.webp",
                "figures": figures,
                "tables": tables,
            })
        figure_records.extend(figures)
        table_records.extend(tables)

        for block in blocks:
            text = re.sub(r"^(?:■\s*)+", "", block["text"]).strip()
            if not text:
                continue
            compact = re.sub(r"\s+", "", text)
            if re.fullmatch(rf"\d*CHAPTER{chapter['number']}", compact, re.I):
                continue
            if looks_like_author_block(text, size=block.get("first_size"), font=block.get("first_font", "")) and len(current_section["paragraphs"]) == 0:
                if not authors:
                    authors = clean_author_text(text, chapter["number"])
                continue
            heading, rest = split_leading_heading(text, size=block.get("first_size"), font=block.get("first_font", ""))
            if heading:
                if current_section["paragraphs"] or current_section["heading"] != "Chapter opening":
                    current_section = {"heading": heading, "paragraphs": []}
                    sections.append(current_section)
                else:
                    current_section["heading"] = heading
                if rest:
                    add_paragraph(current_section, rest, page=page_index + 1)
                    body_chars += len(rest)
                continue
            if re.match(r"FIGURE\s+\d+[-–]\d+", text, re.I):
                add_paragraph(current_section, text, kind="figure", page=page_index + 1)
                body_chars += len(text)
                continue
            if re.match(r"TABLE\s+\d+[-–]\d+", text, re.I):
                add_paragraph(current_section, text, kind="table", page=page_index + 1)
                body_chars += len(text)
                continue
            add_paragraph(current_section, text, page=page_index + 1)
            body_chars += len(text)

    # Merge headings whose only paragraph is a figure/table caption into a useful body section,
    # but keep all extracted text readable.
    headings = [s["heading"] for s in sections if s["heading"] != "Chapter opening"]
    opening = next((s for s in sections if s["paragraphs"]), sections[0])
    summary_paragraph = next((p["text"] for p in opening["paragraphs"] if p.get("kind") == "body"), "")
    summary = summary_paragraph[:900].strip()
    if len(summary_paragraph) > 900:
        cut = max(summary.rfind(". "), summary.rfind("? "), summary.rfind("! "))
        if cut > 320:
            summary = summary[:cut + 1]
        else:
            summary = summary.rsplit(" ", 1)[0] + "…"

    body_parts = []
    for section in sections:
        for paragraph in section.get("paragraphs", []):
            body_parts.append(paragraph["text"])
    body = "\n\n".join(body_parts)
    terms = []
    for heading in headings:
        for word in re.findall(r"[A-Za-z][A-Za-z\-]{4,}", heading):
            if word.upper() in GENERIC_HEADINGS:
                continue
            term = word.title() if word.isupper() else word
            if term not in terms:
                terms.append(term)

    chapter.update({
        "authors": authors or "Harrison's editorial team",
        "summary": summary,
        "sections": sections,
        "headings": headings,
        "key_terms": terms[:10],
        "body": body,
        "body_chars": body_chars,
        "figures": figure_records,
        "tables": table_records,
        "plates": plate_records,
        "source": {
            "part": chapter["part"],
            "pdf": chapter["pdf"],
            "start_page": chapter["start_page"],
            "end_page": chapter["end_page"],
            "label": f"Part 5{chapter['part']} PDF pp. {chapter['start_page']}–{chapter['end_page']}",
        },
        "url": f"chapter/{chapter_filename(chapter['number'], chapter['title'])}",
    })
    return chapter


def extract_dataset() -> dict[str, Any]:
    sections, raw_chapters = collect_chapters()
    documents = {code: fitz.open(str(path)) for code, path in PART_FILES}
    chapters = []
    for raw_chapter in raw_chapters:
        document = documents[raw_chapter["part"]]
        chapter = process_chapter(document, dict(raw_chapter))
        chapters.append(chapter)
        print(f"  {chapter['number']:>3} {chapter['title'][:55]:<55} {chapter['body_chars']:>7} chars")
    for document in documents.values():
        document.close()
    data = {
        "meta": {
            "part": "Part 5",
            "title": "Infectious Diseases",
            "chapters": len(chapters),
            "sections": len(sections),
            "source": "Harrison's Principles of Internal Medicine, 22e",
            "figure_captions": sum(len(c["figures"]) for c in chapters),
            "table_captions": sum(len(c["tables"]) for c in chapters),
        },
        "sections": sections,
        "chapters": chapters,
    }
    return data


def write_dataset(data: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = DATA_DIR / "part5.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    lite = {
        "meta": data["meta"],
        "sections": data["sections"],
        "chapters": [
            {
                "number": c["number"],
                "title": c["title"],
                "section_number": c["section_number"],
                "section_title": c["section_title"],
                "url": c["url"],
                "summary": c["summary"][:260],
                "figures": len(c["figures"]),
                "tables": len(c["tables"]),
                "headings": c["headings"],
                "body": c["body"][:14000],
            }
            for c in data["chapters"]
        ],
    }
    (DATA_DIR / "chapters-lite.json").write_text(json.dumps(lite, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    search = {
        "sections": data["sections"],
        "chapters": [
            {
                "number": c["number"],
                "title": c["title"],
                "section_number": c["section_number"],
                "section_title": c["section_title"],
                "url": c["url"],
                "summary": c["summary"],
                "headings": c["headings"],
                "body": c["body"][:16000],
            }
            for c in data["chapters"]
        ],
    }
    (DATA_DIR / "search.json").write_text(json.dumps(search, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {path} ({path.stat().st_size / 1_000_000:.1f} MB)")



SECTION_ACCENTS = ["#7ce0ca", "#f2b65a", "#e66d4f", "#b9a4ef", "#73c6ff", "#d7e27b"]


def E(value: Any) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def section_accent(number: int) -> str:
    return SECTION_ACCENTS[(number - 1) % len(SECTION_ACCENTS)]


def section_range_text(section: dict[str, Any]) -> str:
    numbers = section.get("chapters") or []
    if not numbers:
        return "—"
    return f"Ch. {min(numbers)}–{max(numbers)}"


def short_summary(text: str, limit: int = 180) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    for marker in (". ", "? ", "! "):
        at = cut.rfind(marker)
        if at > limit * .55:
            return cut[:at + 1]
    return cut.rsplit(" ", 1)[0] + "…"


def word_count(text: str) -> int:
    return len(re.findall(r"\b[\w’'-]+\b", text or ""))


def chapter_by_number(data: dict[str, Any], number: int) -> dict[str, Any] | None:
    return next((c for c in data["chapters"] if c["number"] == number), None)


def footer_html(root: str) -> str:
    return f'''<footer class="site-footer">
      <div class="shell">
        <div class="footer-grid">
          <div>
            <div class="brand" style="margin-bottom:14px"><span class="brand-mark" aria-hidden="true"><i></i></span><span class="brand-copy"><strong>The Contagion Codex</strong><span>Part V · Infectious Diseases</span></span></div>
            <p>A structured, searchable study environment for chapters 124–242 of <em>Harrison’s Principles of Internal Medicine</em>, 22nd edition. Content and figure plates are extracted from the supplied Part 5 reference PDFs.</p>
          </div>
          <div>
            <h2>Study</h2>
            <ul class="footer-links">
              <li><a href="{root}/atlas.html">Chapter atlas</a></li>
              <li><a href="{root}/figures.html">Figure gallery</a></li>
              <li><a href="{root}/index.html#study-tools">Progress &amp; recents</a></li>
            </ul>
          </div>
          <div>
            <h2>Navigation</h2>
            <ul class="footer-links">
              <li><a href="{root}/chapter/124-approach-to-the-patient-with-an-infectious-disease.html">Begin at Chapter 124</a></li>
              <li><a href="{root}/chapter/208-human-immunodeficiency-virus-disease-aids-and-related-disorders.html">HIV / AIDS</a></li>
              <li><a href="{root}/chapter/231-malaria.html">Malaria</a></li>
            </ul>
          </div>
        </div>
        <div class="footer-bottom">
          <span>Harrison’s 22e · Part 5 · 119 chapters · 19 sections</span>
          <span>Static study edition · GitHub Pages ready</span>
        </div>
      </div>
    </footer>'''


def dialogs_html() -> str:
    return '''<dialog id="search-dialog" class="search-dialog" aria-labelledby="search-title">
      <h2 id="search-title" class="sr-only">Search Part 5</h2>
      <form class="search-top" method="dialog">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><circle cx="11" cy="11" r="7"></circle><path d="m20 20-4-4"></path></svg>
        <input id="site-search" type="search" placeholder="Search syndromes, organisms, drugs, signs…" autocomplete="off" aria-label="Search Part 5">
        <button value="cancel" aria-label="Close search">✕</button>
      </form>
      <ul id="search-results" class="search-results" aria-live="polite"><li class="search-empty">Search chapters, syndromes, organisms, drugs, or clinical signs.</li></ul>
    </dialog>
    <dialog id="lightbox" class="lightbox" aria-label="Figure viewer">
      <figure>
        <div class="lightbox-bar">
          <span data-lightbox-label>Figure plate</span>
          <form method="dialog"><button class="dialog-close" aria-label="Close figure">✕</button></form>
        </div>
        <img alt="">
        <figcaption></figcaption>
      </figure>
    </dialog>'''


def page_shell(title: str, description: str, root: str, content: str, *, active: str = "", body_data: str = "", accent: str | None = None) -> str:
    style = f' style="--accent:{accent};"' if accent else ""
    atlas_current = ' aria-current="page"' if active == "atlas" else ""
    figures_current = ' aria-current="page"' if active == "figures" else ""
    return f'''<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  <meta name="theme-color" content="#06100d">
  <meta name="description" content="{E(description)}">
  <meta property="og:title" content="{E(title)}">
  <meta property="og:description" content="{E(description)}">
  <meta property="og:type" content="website">
  <title>{E(title)}</title>
  <link rel="stylesheet" href="{root}/assets/css/site.css">
</head>
<body data-root="{E(root)}" data-total-chapters="119"{body_data}{style}>
  <a class="skip-link" href="#main">Skip to content</a>
  <header class="site-header">
    <div class="shell header-inner">
      <a class="brand" href="{root}/index.html" aria-label="The Contagion Codex home">
        <span class="brand-mark" aria-hidden="true"><i></i></span>
        <span class="brand-copy"><strong>The Contagion Codex</strong><span>Harrison’s 22e · Part V</span></span>
      </a>
      <nav class="site-nav" aria-label="Primary">
        <a href="{root}/atlas.html"{atlas_current}>Atlas</a>
        <a href="{root}/figures.html"{figures_current}>Figures</a>
        <a href="{root}/index.html#study-tools">Progress</a>
      </nav>
      <button class="header-action" type="button" data-open-search aria-label="Search all chapters">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><circle cx="11" cy="11" r="7"></circle><path d="m20 20-4-4"></path></svg>
        Search <kbd>⌘K</kbd>
      </button>
    </div>
  </header>
  <main id="main">
    {content}
  </main>
  {footer_html(root)}
  {dialogs_html()}
  <script src="{root}/assets/js/app.js" defer></script>
</body>
</html>
'''


def constellation_svg(data: dict[str, Any], root: str) -> str:
    total = len(data["sections"])
    cx = cy = 150
    radius = 112
    parts = []
    for index, section in enumerate(data["sections"]):
        angle = (2 * math.pi * index / total) - math.pi / 2
        x = cx + radius * math.cos(angle)
        y = cy + radius * math.sin(angle)
        parts.append(
            f'<line class="spoke" x1="{cx}" y1="{cy}" x2="{x:.2f}" y2="{y:.2f}"></line>'
            f'<a href="{root}/atlas.html?section={section["number"]}" aria-label="Section {section["number"]}: {E(section["title"])}">'
            f'<title>Section {section["number"]}: {E(section["title"])}</title>'
            f'<circle class="node" cx="{x:.2f}" cy="{y:.2f}" r="3.3"></circle>'
            f'<text x="{x:.2f}" y="{y + 10.5:.2f}" text-anchor="middle">{int(section["number"]):02d}</text>'
            f'</a>'
        )
    return f'''<div class="constellation-card" aria-label="Part 5 section constellation">
      <svg class="constellation-svg" viewBox="0 0 300 300" role="img" aria-label="Nineteen sections arranged around the 119 chapters of Part 5">
        <circle class="ring" cx="150" cy="150" r="112"></circle>
        <circle class="ring" cx="150" cy="150" r="82"></circle>
        <circle class="arc" cx="150" cy="150" r="132"></circle>
        {''.join(parts)}
      </svg>
      <div class="constellation-core"><strong>{data["meta"]["chapters"]}</strong><span>chapters · 19 sections</span></div>
    </div>'''


def figure_preview(data: dict[str, Any], root: str) -> str:
    selected = []
    for number in (124, 183, 208, 231):
        chapter = chapter_by_number(data, number)
        if not chapter:
            continue
        plate = next((p for p in chapter["plates"] if p.get("figures")), None)
        if plate:
            selected.append((chapter, plate))
    if len(selected) < 4:
        for chapter in data["chapters"]:
            for plate in chapter["plates"]:
                if plate.get("figures") and all(plate is not item[1] for item in selected):
                    selected.append((chapter, plate))
                    break
            if len(selected) == 4:
                break
    cards = []
    for chapter, plate in selected[:4]:
        figure = plate["figures"][0]
        label = f'Fig. {figure["number"]} · Ch. {chapter["number"]}'
        cards.append(f'''<a class="figure-preview" href="{root}/{E(chapter["url"])}#visuals">
          <img src="{root}/{E(plate["asset"])}" alt="{E(figure["caption"][:160])}" loading="lazy">
          <span>{E(label)}</span>
        </a>''')
    return "".join(cards)


def render_home(data: dict[str, Any]) -> str:
    root = "."
    meta = data["meta"]
    section_cards = []
    for section in data["sections"]:
        accent = section_accent(section["number"])
        section_cards.append(f'''<a class="section-card" style="--accent:{accent}" href="atlas.html?section={section["number"]}">
          <div><span class="section-no">SECTION {int(section["number"]):02d}</span><h3>{E(section["title"])}</h3></div>
          <footer><span>{section_range_text(section)}</span><span>{len(section["chapters"])} chapters <b class="arrow">↗</b></span></footer>
        </a>''')
    content = f'''<section class="hero">
      <div class="shell">
        <div class="hero-grid">
          <div>
            <div class="hero-kicker"><span class="eyebrow">Harrison’s 22e · Part V · Chapters 124–242</span></div>
            <h1><span>Infectious</span><span class="hero-outline">Diseases</span></h1>
            <p class="hero-copy">A field codex for the organisms, syndromes, and therapeutic decisions that define infectious disease medicine. Read the full chapter text, follow the source figures, test your recall, and keep a ledger of what you have mastered.</p>
            <div class="hero-actions">
              <a class="btn btn-primary" href="atlas.html">Enter the chapter atlas <span aria-hidden="true">→</span></a>
              <button class="btn btn-ghost" type="button" data-open-search>Search the codex</button>
            </div>
          </div>
          {constellation_svg(data, root)}
        </div>
        <div class="stat-strip">
          <div class="stat"><strong>{meta["chapters"]}</strong><span>chapters</span></div>
          <div class="stat"><strong>{meta["sections"]}</strong><span>sections</span></div>
          <div class="stat"><strong>{meta["figure_captions"]}</strong><span>figure captions</span></div>
          <div class="stat"><strong>{meta["table_captions"]}</strong><span>table references</span></div>
        </div>
      </div>
    </section>

    <section class="section-block" aria-labelledby="sections-title">
      <div class="shell">
        <div class="section-heading">
          <div><span class="eyebrow">The map</span><h2 id="sections-title">Nineteen routes through Part V</h2><p>From fundamental pathogenesis to the last helminth. Each route opens the atlas pre-filtered to its chapters.</p></div>
          <a class="text-link" href="atlas.html">View all 119 chapters →</a>
        </div>
        <div class="section-grid">{''.join(section_cards)}</div>
      </div>
    </section>

    <section class="section-block" id="study-tools" aria-labelledby="tools-title">
      <div class="shell">
        <div class="section-heading">
          <div><span class="eyebrow">Study desk</span><h2 id="tools-title">Read. Recall. Return.</h2><p>Progress is stored on this device. No account, no server, no interruption.</p></div>
        </div>
        <div class="study-grid">
          <article class="panel panel--paper">
            <span class="mono-label">Reading ledger</span>
            <div class="progress-display">
              <div class="progress-ring" data-progress-ring><strong data-progress-percent>0%</strong><span>complete</span></div>
              <div class="progress-copy"><strong><span data-read-count>0</span> of {meta["chapters"]} chapters marked read</strong><p>Use the button on any chapter page to add it to your ledger. The atlas and this ring update immediately.</p></div>
            </div>
            <div class="mini-actions">
              <a class="btn btn-small is-hidden" data-continue-reading href="atlas.html">Continue reading</a>
              <a class="btn btn-small" href="atlas.html">Browse the atlas</a>
              <button class="btn btn-small" type="button" data-random-chapter>Random ward round</button>
            </div>
          </article>
          <article class="panel ward-card">
            <span class="mono-label">Ward round</span>
            <h3>Where next?</h3>
            <p>Let the codex choose a chapter. The aim is not coverage for its own sake — it is to keep returning to the bedside question: what is the likeliest process, and what would change management?</p>
            <div class="ward-result" data-ward-result><span class="muted">Press the button to draw a chapter.</span></div>
            <button class="btn btn-ghost" type="button" data-random-chapter>Draw a chapter <span aria-hidden="true">↗</span></button>
          </article>
          <article class="panel">
            <span class="mono-label">Recent rooms</span>
            <h3 style="font-size:1.45rem;margin:12px 0 0">Previously visited</h3>
            <ul class="recent-list" data-recent-list><li><span class="muted">No chapters visited yet.</span></li></ul>
          </article>
          <article class="panel">
            <span class="mono-label">Visual archive</span>
            <h3 style="font-size:1.45rem;margin:12px 0 16px">Figures, as printed</h3>
            <div class="figure-preview-grid" style="grid-template-columns:repeat(2,1fr)">{figure_preview(data, root)}</div>
            <div class="mini-actions"><a class="btn btn-small" href="figures.html">Open full figure gallery</a></div>
          </article>
        </div>
      </div>
    </section>

    <section class="section-block" aria-labelledby="method-title">
      <div class="shell narrow">
        <span class="eyebrow">How to use the codex</span>
        <h2 id="method-title" style="margin:12px 0 28px">A primary source, reorganized for understanding.</h2>
        <div class="section-grid" style="grid-template-columns:repeat(3,1fr)">
          <article class="panel"><span class="mono-label">01 · Orient</span><h3 style="font-size:1.4rem;margin:14px 0 8px">Start with the frame</h3><p class="muted">Each chapter opens with a direct excerpt, author line, source page range, and a structural outline before the full text.</p></article>
          <article class="panel"><span class="mono-label">02 · Read</span><h3 style="font-size:1.4rem;margin:14px 0 8px">Stay with the source</h3><p class="muted">The read view keeps the complete extracted chapter, preserves headings, and exposes table and figure references without paraphrase.</p></article>
          <article class="panel"><span class="mono-label">03 · Recall</span><h3 style="font-size:1.4rem;margin:14px 0 8px">Close the loop</h3><p class="muted">Grounded quizzes check chapter order, section membership, and headings. Self-check cards use the chapter’s own sections as prompts.</p></article>
        </div>
        <p class="no-js-note">Tip: press <strong>⌘K</strong> or <strong>Ctrl K</strong> anywhere to search the entire Part 5 corpus. Figure and table plates are optimised page images from the source PDFs; open them in the figure viewer for full resolution.</p>
      </div>
    </section>'''
    return page_shell(
        "The Contagion Codex · Harrison’s Part 5 Infectious Diseases",
        "A complete, searchable study environment for Harrison’s Principles of Internal Medicine, 22e, Part 5: Infectious Diseases, chapters 124–242.",
        root,
        content,
        active="home",
    )


def render_atlas(data: dict[str, Any]) -> str:
    chapters = data["chapters"]
    section_chips = ['<button class="chip" type="button" data-section-filter="all" aria-pressed="true">All sections</button>']
    for section in data["sections"]:
        section_chips.append(f'<button class="chip" type="button" data-section-filter="{section["number"]}" aria-pressed="false">{int(section["number"]):02d} · {E(section["title"])}</button>')
    cards = []
    for chapter in chapters:
        accent = section_accent(chapter["section_number"])
        searchable = " ".join([chapter["title"], chapter["section_title"], chapter["summary"][:700]] + chapter["headings"][:40])
        cards.append(f'''<article class="chapter-card" data-chapter-card data-chapter="{chapter["number"]}" data-section="{chapter["section_number"]}" data-title="{E(chapter["title"])}" data-figures="{len(chapter["figures"])}" data-search="{E(searchable)}" style="--accent:{accent}">
          <div class="num">CHAPTER {chapter["number"]}</div>
          <div><h3><a href="{E(chapter["url"])}">{E(chapter["title"])}</a></h3><div class="section-name">S{int(chapter["section_number"]):02d} · {E(chapter["section_title"])}</div></div>
          <p class="card-summary">{E(short_summary(chapter["summary"], 180))}</p>
          <footer><span>{len(chapter["figures"])} fig · {len(chapter["tables"])} tab</span><span>{chapter["source"]["start_page"]}–{chapter["source"]["end_page"]} pp</span></footer>
        </article>''')
    content = f'''<section class="page-hero">
      <div class="wide-shell">
        <span class="eyebrow">Chapter atlas · 124–242</span>
        <h1>Every chapter,<br><em>one field index.</em></h1>
        <p>Filter by section, search for an organism or syndrome, then enter the chapter. Read chapters are marked automatically.</p>
      </div>
    </section>
    <div class="atlas-toolbar">
      <div class="wide-shell">
        <div class="toolbar-row">
          <label class="search-field"><svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><circle cx="11" cy="11" r="7"></circle><path d="m20 20-4-4"></path></svg><input id="atlas-search" type="search" placeholder="Filter chapters by organism, syndrome, sign…" autocomplete="off" aria-label="Filter chapters"></label>
          <select class="select" id="atlas-sort" aria-label="Sort chapters"><option value="number">Chapter order</option><option value="title">Title A–Z</option><option value="figures">Most figures</option></select>
          <span class="atlas-count" data-atlas-count>{len(chapters)} chapters</span>
        </div>
        <div class="filter-chips" aria-label="Filter by section">{''.join(section_chips)}</div>
      </div>
    </div>
    <section class="shell" style="padding-bottom:100px">
      <div class="chapter-grid" data-atlas-grid>{''.join(cards)}</div>
      <div class="atlas-empty" data-atlas-empty><h2>No chapter matched.</h2><p>Try a different organism, syndrome, or section filter.</p></div>
    </section>'''
    return page_shell(
        "Chapter Atlas · The Contagion Codex",
        "Browse and filter all 119 chapters of Harrison’s Part 5 Infectious Diseases.",
        ".",
        content,
        active="atlas",
    )


def render_figures(data: dict[str, Any]) -> str:
    tiles = []
    chapter_options = ['<option value="all">All chapters</option>']
    for chapter in data["chapters"]:
        if chapter["plates"]:
            chapter_options.append(f'<option value="{chapter["number"]}">{chapter["number"]} — {E(chapter["title"])}</option>')
        for plate in chapter["plates"]:
            for figure in plate.get("figures", []):
                src = f"./{plate['asset']}"
                search_text = f'{chapter["title"]} {figure["number"]} {figure["caption"]}'
                tiles.append(f'''<figure class="figure-tile" data-figure-tile data-chapter="{chapter["number"]}" data-title="{E(search_text)}">
                  <button type="button" data-lightbox-src="{E(src)}" data-lightbox-label="Fig. {E(figure["number"])} · Chapter {chapter["number"]}" data-lightbox-alt="{E(figure["caption"][:220])}" data-lightbox-caption="{E(figure["caption"])}">
                    <img src="{E(src)}" alt="{E(figure["caption"][:180])}" loading="lazy">
                  </button>
                  <figcaption><strong>Fig. {E(figure["number"])} · Ch. {chapter["number"]}</strong><span>{E(short_summary(figure["caption"], 240))}</span><span style="margin-top:8px"><a href="{E(chapter["url"])}#visuals">Open chapter →</a></span></figcaption>
                </figure>''')
    content = f'''<section class="page-hero">
      <div class="wide-shell">
        <span class="eyebrow">Visual archive · {data["meta"]["figure_captions"]} figure captions</span>
        <h1>Figures,<br><em>as printed.</em></h1>
        <p>Every page containing a figure caption is rendered from the source PDF. Open any plate for a full-resolution reading view.</p>
      </div>
    </section>
    <div class="atlas-toolbar">
      <div class="wide-shell">
        <div class="toolbar-row">
          <label class="search-field"><svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><circle cx="11" cy="11" r="7"></circle><path d="m20 20-4-4"></path></svg><input id="figure-search" type="search" placeholder="Search figure captions…" autocomplete="off" aria-label="Search figure captions"></label>
          <select class="select" id="figure-chapter" aria-label="Filter figures by chapter">{''.join(chapter_options)}</select>
          <span class="atlas-count" data-figure-count>{len(tiles)} figures</span>
        </div>
      </div>
    </div>
    <section class="wide-shell" style="padding-bottom:100px">
      <div class="figure-gallery" data-figure-gallery>{''.join(tiles)}</div>
      <div class="atlas-empty" data-figure-empty><h2>No figure matched.</h2><p>Try another caption term or chapter.</p></div>
    </section>'''
    return page_shell(
        "Visual Archive · The Contagion Codex",
        "Authentic figure plates from Harrison’s Part 5 Infectious Diseases.",
        ".",
        content,
        active="figures",
    )


def render_paragraph(paragraph: dict[str, Any]) -> str:
    kind = paragraph.get("kind", "body")
    text = paragraph.get("text", "")
    if kind == "table":
        return f'<div class="paragraph--table" role="note">{E(text)}<span class="table-note">Source table · see the Visuals tab for the printed page plate.</span></div>'
    if kind == "figure":
        return f'<div class="paragraph--figure" role="note">{E(text)}<span class="table-note">Source figure caption · see the Visuals tab for the printed page plate.</span></div>'
    return f'<p>{E(text)}</p>'


def render_reader_sections(chapter: dict[str, Any]) -> str:
    sections = [s for s in chapter["sections"] if s.get("paragraphs")]
    if not sections:
        sections = [{"heading": "Chapter text", "paragraphs": [{"kind": "body", "text": chapter["body"]}]}]
    blocks = []
    for index, section in enumerate(sections, start=1):
        heading = section["heading"]
        slug = f"s-{index:02d}-{slugify(heading)}"
        paragraphs = "".join(render_paragraph(p) for p in section["paragraphs"])
        blocks.append(f'''<details class="chapter-section" id="{slug}" open>
          <summary><span class="section-index">{index:02d}</span><h2>{E(heading)}</h2></summary>
          {paragraphs}
        </details>''')
    return "".join(blocks)


def render_outline(chapter: dict[str, Any]) -> str:
    items = []
    sections = [s for s in chapter["sections"] if s.get("paragraphs")]
    for index, section in enumerate(sections, start=1):
        slug = f"s-{index:02d}-{slugify(section['heading'])}"
        items.append(f'<li><a href="#{slug}">{E(section["heading"])}</a></li>')
    return "".join(items)


def plate_buttons(chapter: dict[str, Any]) -> str:
    cards = []
    for plate in chapter["plates"]:
        captions = []
        for figure in plate.get("figures", []):
            captions.append(f'<p><strong style="color:var(--amber)">Fig. {E(figure["number"])}</strong> {E(short_summary(figure["caption"], 360))}</p>')
        for table in plate.get("tables", []):
            captions.append(f'<p><strong style="color:var(--teal)">Table {E(table["number"])}</strong> {E(short_summary(table["caption"], 260))}</p>')
        label = "Figure plate" if plate.get("figures") else "Table plate"
        all_items = plate.get("figures", []) + plate.get("tables", [])
        first_caption = all_items[0].get("caption", "Source page plate") if all_items else "Source page plate"
        joined_caption = " ".join(item.get("caption", "") for item in all_items)
        cards.append(f'''<article class="plate-card">
          <button type="button" data-lightbox-src="../{E(plate["asset"])}" data-lightbox-label="{E(label)} · Chapter {chapter["number"]} · PDF page {plate["page"]}" data-lightbox-alt="{E(first_caption)}" data-lightbox-caption="{E(joined_caption)}">
            <img src="../{E(plate["asset"])}" alt="{E(label)} for Chapter {chapter["number"]}, source PDF page {plate["page"]}" loading="lazy">
          </button>
          <div class="plate-body"><h3>{E(label)} · p. {plate["page"]}</h3>{''.join(captions) or "<p>Source page containing a table or figure.</p>"}<span class="plate-page">{E(label)} · Part 5{E(chapter["source"]["part"])} PDF</span></div>
        </article>''')
    if not cards:
        cards.append('<div class="panel"><h3 style="font-size:1.5rem">No figure or table plate on this chapter’s extracted pages.</h3><p class="muted">The chapter text remains complete in the Read tab.</p></div>')
    return "".join(cards)


def render_table_extracts(chapter: dict[str, Any]) -> str:
    if not chapter["tables"]:
        return ""
    blocks = []
    for table in chapter["tables"]:
        blocks.append(f'''<details class="table-extract">
          <summary>Table {E(table["number"])} · source PDF page {table["page"]}</summary>
          <p>{E(table["caption"])}</p>
        </details>''')
    return f'''<div style="margin-top:34px"><span class="eyebrow">Table index</span><h2 style="font-size:2rem;margin:8px 0 0">Captions &amp; source pages</h2><div class="table-stack">{''.join(blocks)}</div></div>'''


def render_quiz(chapter: dict[str, Any], sections: list[dict[str, Any]], chapters: list[dict[str, Any]]) -> str:
    questions = build_quiz(chapter, sections, chapters)
    fieldsets = []
    for index, question in enumerate(questions, start=1):
        options = "".join(
            f'<label class="quiz-option"><input type="radio" name="q{index}" value="{E(option)}"><span>{E(option)}</span></label>'
            for option in question["options"]
        )
        fieldsets.append(f'''<fieldset class="quiz-question" data-quiz-question data-correct="{E(question["correct"])}" data-explanation="{E(question["explanation"])}">
          <legend><span class="mono" style="color:var(--vermilion)">{index:02d}</span> {E(question["prompt"])}</legend>
          {options}
          <div class="quiz-feedback" aria-live="polite"></div>
        </fieldset>''')
    return f'''<form class="quiz-card" data-quiz>
      <span class="mono-label">Grounded recall</span>
      <h2>Three checks from the chapter map</h2>
      <p class="muted" style="color:var(--paper-muted)">These questions are generated only from the extracted outline: section membership, chapter number, and chapter headings. They do not invent clinical facts.</p>
      {''.join(fieldsets)}
      <div class="quiz-actions"><button class="btn btn-primary" type="submit">Check answers</button><span class="quiz-score" data-quiz-score>0/3</span></div>
    </form>'''


def render_flashcards(chapter: dict[str, Any]) -> str:
    cards = []
    count = 0
    for section in chapter["sections"]:
        paragraphs = section.get("paragraphs") or []
        first_body = next((p["text"] for p in paragraphs if p.get("kind") == "body"), "")
        if not first_body:
            continue
        count += 1
        cards.append(f'''<details class="flashcard">
          <summary>{E(section["heading"])}</summary>
          <p>{E(short_summary(first_body, 420))}</p>
        </details>''')
        if count >= 8:
            break
    if not cards:
        cards.append('<p class="muted">No section-level self-check prompts were extracted for this chapter.</p>')
    return f'''<aside>
      <span class="eyebrow">Self-check</span>
      <h2 style="font-size:2rem;margin:8px 0 12px">Explain it back</h2>
      <p class="muted">Open a section heading and use the extracted opening text as your answer frame. Then return to the Read tab if you need the full context.</p>
      {''.join(cards)}
    </aside>'''


def render_chapter_page(data: dict[str, Any], chapter: dict[str, Any]) -> str:
    chapters = data["chapters"]
    index = chapters.index(chapter)
    previous = chapters[index - 1] if index > 0 else None
    following = chapters[index + 1] if index + 1 < len(chapters) else None
    accent = section_accent(chapter["section_number"])
    body_data = f' data-chapter="{chapter["number"]}"'
    section_link = f'<a href="../atlas.html?section={chapter["section_number"]}">Section {int(chapter["section_number"]):02d} · {E(chapter["section_title"])}</a>'
    oriented = f'''<div class="orient-grid">
      <div>
        <section class="summary-card" aria-labelledby="opening-title">
          <span class="mono-label">Opening frame · direct excerpt</span>
          <blockquote id="opening-title" style="margin-top:20px">“{E(chapter["summary"])}”</blockquote>
          <div class="source-note">Source: {E(chapter["source"]["label"])} · not paraphrased</div>
        </section>
        <div class="fact-grid">
          <div class="fact"><strong>{chapter["source"]["start_page"]}–{chapter["source"]["end_page"]}</strong><span>source PDF pages</span></div>
          <div class="fact"><strong>{word_count(chapter["body"]):,}</strong><span>extracted words</span></div>
          <div class="fact"><strong>{len(chapter["figures"])}</strong><span>figure captions</span></div>
          <div class="fact"><strong>{len(chapter["tables"])}</strong><span>table captions</span></div>
        </div>
      </div>
      <aside class="compass-card">
        <span class="eyebrow">Chapter compass</span>
        <h2 style="font-size:2rem;margin:8px 0 0">Sections in this chapter</h2>
        <ol class="outline-list">{render_outline(chapter)}</ol>
        <div class="key-terms">{''.join(f'<span class="key-term">{E(term)}</span>' for term in chapter["key_terms"])}</div>
        <div class="mini-actions"><button class="btn btn-small" type="button" data-goto-tab="read">Begin reading →</button></div>
      </aside>
    </div>'''

    read = f'''<div class="reader-controls">
      <button class="btn btn-small" type="button" data-collapse-sections>Collapse sections</button>
      <span class="mono-label">Full extracted text · tables and figure captions retained</span>
    </div>
    <div class="reading-layout">
      <aside class="reading-rail"><h2>Chapter outline</h2><ol class="outline-list">{render_outline(chapter)}</ol></aside>
      <article class="reader prose">{render_reader_sections(chapter)}</article>
    </div>'''

    visuals = f'''<span class="eyebrow">Visual evidence</span>
    <h2 style="font-size:clamp(2rem,4vw,3.4rem);margin:8px 0 24px">Printed plates from the source</h2>
    <div class="visual-grid">{plate_buttons(chapter)}</div>
    {render_table_extracts(chapter)}'''

    recall = f'''<div class="recall-layout">{render_quiz(chapter, data["sections"], chapters)}{render_flashcards(chapter)}</div>'''

    source = f'''<section class="source-card">
      <span class="eyebrow">Traceability</span>
      <h2 style="font-size:clamp(2rem,4vw,3.3rem);margin:8px 0 18px">Where this chapter comes from</h2>
      <p>The text, table captions, and figure plates on this page were extracted from the supplied Harrison’s 22e Part 5 reference PDFs. The body text is presented as extracted rather than paraphrased; the opening frame is a direct excerpt.</p>
      <dl>
        <dt>Citation</dt><dd><em>Harrison’s Principles of Internal Medicine</em>, 22nd ed., Part 5 — Infectious Diseases, Chapter {chapter["number"]}: {E(chapter["title"])}.</dd>
        <dt>Source PDF</dt><dd>{E(chapter["source"]["pdf"])}</dd>
        <dt>Page range</dt><dd>{E(chapter["source"]["label"])}</dd>
        <dt>Authors</dt><dd>{E(chapter["authors"])}</dd>
        <dt>Figures</dt><dd>{len(chapter["figures"])} captions · {len(chapter["plates"])} source page plates</dd>
        <dt>Tables</dt><dd>{len(chapter["tables"])} captions</dd>
      </dl>
    </section>'''

    prev_next = []
    if previous:
        prev_next.append(f'<a href="../{E(previous["url"])}"><span class="dir">← Previous chapter</span><span class="title">{previous["number"]} — {E(previous["title"])}</span></a>')
    if following:
        prev_next.append(f'<a class="next" href="../{E(following["url"])}"><span class="dir">Next chapter →</span><span class="title">{following["number"]} — {E(following["title"])}</span></a>')
    prev_next_html = f'<nav class="prev-next" aria-label="Chapter navigation">{"".join(prev_next)}</nav>' if prev_next else ""

    content = f'''<div class="read-progress" id="read-progress" aria-hidden="true"></div>
    <section class="chapter-hero">
      <div class="shell">
        <nav class="breadcrumb" aria-label="Breadcrumb"><a href="../index.html">Codex</a><span>/</span><a href="../atlas.html">Atlas</a><span>/</span>{section_link}<span>/</span><span>Chapter {chapter["number"]}</span></nav>
        <div class="chapter-head-grid">
          <div>
            <div class="chapter-number">{chapter["number"]}</div>
            <h1>{E(chapter["title"])}</h1>
            <div class="chapter-authors">{E(chapter["authors"])}</div>
            <div class="chapter-meta"><span>Section {int(chapter["section_number"]):02d} · {E(chapter["section_title"])}</span><span>{E(chapter["source"]["label"])}</span><span>{len(chapter["plates"])} source plates</span></div>
          </div>
          <div class="chapter-tools">
            <button class="btn btn-primary" type="button" data-read-toggle data-chapter="{chapter["number"]}" aria-pressed="false">Mark chapter read</button>
            <a class="btn btn-ghost" href="../figures.html">Figure gallery</a>
            <a class="btn btn-ghost" href="../atlas.html?section={chapter["section_number"]}">Section atlas</a>
          </div>
        </div>
      </div>
    </section>
    <div class="reading-toolbar">
      <div class="shell reading-toolbar-inner">
        <div class="tabs" role="tablist" aria-label="Chapter views" data-tabs>
          <button class="tab" type="button" role="tab" id="tab-orient" aria-controls="orient" aria-selected="true" data-tab="orient">Orient</button>
          <button class="tab" type="button" role="tab" id="tab-read" aria-controls="read" aria-selected="false" tabindex="-1" data-tab="read">Read</button>
          <button class="tab" type="button" role="tab" id="tab-visuals" aria-controls="visuals" aria-selected="false" tabindex="-1" data-tab="visuals">Visuals</button>
          <button class="tab" type="button" role="tab" id="tab-recall" aria-controls="recall" aria-selected="false" tabindex="-1" data-tab="recall">Recall</button>
          <button class="tab" type="button" role="tab" id="tab-source" aria-controls="source" aria-selected="false" tabindex="-1" data-tab="source">Source</button>
        </div>
        <div class="font-tools" aria-label="Reading text size"><button type="button" data-font-action="dec" aria-label="Decrease reading text size">A−</button><button type="button" data-font-action="reset" aria-label="Reset reading text size">A</button><button type="button" data-font-action="inc" aria-label="Increase reading text size">A+</button></div>
      </div>
    </div>
    <div class="shell">
      <section class="tab-panel is-active" id="orient" role="tabpanel" aria-labelledby="tab-orient" data-panel="orient">{oriented}</section>
      <section class="tab-panel" id="read" role="tabpanel" aria-labelledby="tab-read" data-panel="read" hidden>{read}</section>
      <section class="tab-panel" id="visuals" role="tabpanel" aria-labelledby="tab-visuals" data-panel="visuals" hidden>{visuals}</section>
      <section class="tab-panel" id="recall" role="tabpanel" aria-labelledby="tab-recall" data-panel="recall" hidden>{recall}</section>
      <section class="tab-panel" id="source" role="tabpanel" aria-labelledby="tab-source" data-panel="source" hidden>{source}</section>
      {prev_next_html}
    </div>'''
    return page_shell(
        f"Chapter {chapter['number']} · {chapter['title']} · Contagion Codex",
        short_summary(chapter["summary"], 170),
        "..",
        content,
        active="",
        body_data=body_data,
        accent=accent,
    )


def render_404(data: dict[str, Any]) -> str:
    content = '''<section class="page-hero"><div class="shell narrow"><span class="eyebrow">404 · Missing specimen</span><h1>This route is not<br><em>in the atlas.</em></h1><p>The page may have moved, or the chapter URL may be incomplete. Return to the chapter atlas or search the codex.</p><div class="hero-actions"><a class="btn btn-primary" href="./atlas.html">Open the atlas</a><button class="btn btn-ghost" type="button" data-open-search>Search all chapters</button></div></div></section>'''
    return page_shell("Page not found · The Contagion Codex", "This page was not found in the Part 5 atlas.", ".", content)


def render_readme(data: dict[str, Any]) -> str:
    return f'''# The Contagion Codex — Harrison’s Part 5

A self-contained static study site for **Harrison’s Principles of Internal Medicine, 22e, Part 5: Infectious Diseases**, chapters 124–242.

## What is included

- {data["meta"]["chapters"]} chapter pages with complete extracted text.
- {data["meta"]["sections"]} section routes and a searchable atlas.
- {data["meta"]["figure_captions"]} figure captions with rendered source-page plates.
- {data["meta"]["table_captions"]} table captions with source-page visual plates.
- Client-side search, reading progress, recent chapters, self-check quizzes, reading font controls, and a figure lightbox.
- No server, framework, account, or external API is required.

## Preview locally

From this folder:

```bash
python3 -m http.server 4173
```

Then open <http://localhost:4173/>.

## Regenerate from the source PDFs

From the repository root:

```bash
python3 -m pip install --target .tools pymupdf pillow
cd harrisions-internal-med-p5
python3 scripts/extract_part5.py --all
```

Extraction reads the compressed Part 5 PDFs, uses the PDF outline to assign chapter page ranges, renders source-page figure plates, and writes all HTML.

## Verify

```bash
cd harrisions-internal-med-p5
python3 scripts/verify_site.py
```

## GitHub Pages

The site uses only relative links and includes `.nojekyll`. Publish the contents of this folder with GitHub Pages (or any static host). For a project site, the folder should be the published root.

## Content note

The body text and figure plates are extracted from the supplied reference PDFs. The site is a study aid; verify clinical decisions against the current edition and local guidance.
'''


def render_plates(data: dict[str, Any], force: bool = False) -> None:
    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    pages_by_part: dict[str, dict[int, dict[str, Any]]] = {}
    for chapter in data["chapters"]:
        for plate in chapter["plates"]:
            pages_by_part.setdefault(plate["part"], {})[plate["page"]] = plate
    for part, pdf_path in PART_FILES:
        wanted = pages_by_part.get(part, {})
        if not wanted:
            continue
        document = fitz.open(str(pdf_path))
        for page_number, plate in sorted(wanted.items()):
            target = ROOT / plate["asset"]
            if target.exists() and not force:
                continue
            page = document[page_number - 1]
            pixmap = page.get_pixmap(dpi=120, alpha=False)
            target.parent.mkdir(parents=True, exist_ok=True)
            image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
            if image.width > 1300:
                ratio = 1300 / image.width
                image = image.resize((1300, int(image.height * ratio)), Image.LANCZOS)
            image.save(target, "WEBP", quality=74, method=6)
        document.close()
        print(f"Rendered {len(wanted)} plates for Part 5{part}.")
    for chapter in data["chapters"]:
        for plate in chapter["plates"]:
            path = ROOT / plate["asset"]
            if path.exists():
                with Image.open(path) as image:
                    plate["width"], plate["height"] = image.size


def generate_site(data: dict[str, Any]) -> None:
    CHAPTER_DIR.mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    (ROOT / "index.html").write_text(render_home(data), encoding="utf-8")
    (ROOT / "atlas.html").write_text(render_atlas(data), encoding="utf-8")
    (ROOT / "figures.html").write_text(render_figures(data), encoding="utf-8")
    (ROOT / "404.html").write_text(render_404(data), encoding="utf-8")
    (ROOT / "README.md").write_text(render_readme(data), encoding="utf-8")
    for chapter in data["chapters"]:
        path = ROOT / chapter["url"]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render_chapter_page(data, chapter), encoding="utf-8")
    print(f"Generated index, atlas, figure gallery, 404, README, and {len(data['chapters'])} chapter pages.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-only", action="store_true", help="Only extract JSON data")
    parser.add_argument("--verify-assets", action="store_true", help="Verify rendered plate assets")
    parser.add_argument("--all", action="store_true", help="Extract data, render plates, and generate the site")
    parser.add_argument("--force-plates", action="store_true", help="Re-render all plate images")
    args = parser.parse_args()

    print("Extracting Part 5 outline and chapter text…")
    data = extract_dataset()
    assert_dataset_complete(data)
    write_dataset(data)
    print(f"Extracted {len(data['chapters'])} chapters in {len(data['sections'])} sections.")

    if args.verify_assets:
        missing = []
        for chapter in data["chapters"]:
            for plate in chapter.get("plates", []):
                path = ROOT / plate["asset"]
                if not path.exists() or path.stat().st_size == 0:
                    missing.append(str(path.relative_to(ROOT)))
        if missing:
            raise SystemExit(f"Missing {len(missing)} plate assets; first: {missing[0]}")
        print("All plate assets exist.")
        return

    if args.data_only:
        return

    render_plates(data, force=args.force_plates)
    write_dataset(data)
    generate_site(data)


if __name__ == "__main__":
    main()
