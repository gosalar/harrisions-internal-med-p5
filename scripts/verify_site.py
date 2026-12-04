#!/usr/bin/env python3
"""Static completeness, link, and asset audit for the Part 5 site."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "part5.json"
errors: list[str] = []
checks = 0


def check(condition: bool, message: str) -> None:
    global checks
    checks += 1
    if not condition:
        errors.append(message)


def main() -> int:
    check(DATA.exists(), "Missing data/part5.json")
    if not DATA.exists():
        return report()
    data = json.loads(DATA.read_text(encoding="utf-8"))
    chapters = data.get("chapters", [])
    sections = data.get("sections", [])
    meta = data.get("meta", {})

    check(len(chapters) == 119, f"Expected 119 chapters, found {len(chapters)}")
    check(len(sections) == 19, f"Expected 19 sections, found {len(sections)}")
    check(len({c['number'] for c in chapters}) == len(chapters), "Chapter numbers are not unique")
    check(len({c['title'] for c in chapters}) == len(chapters), "Chapter titles are not unique")

    for chapter in chapters:
        number = chapter["number"]
        page = ROOT / chapter["url"]
        check(page.exists(), f"Chapter page missing: {chapter['url']}")
        check(len(chapter.get("body", "")) >= 1000, f"Chapter {number} body is too short")
        check(bool(chapter.get("summary")), f"Chapter {number} has no summary")
        check(bool(chapter.get("authors")), f"Chapter {number} has no author line")
        check(chapter["source"]["start_page"] <= chapter["source"]["end_page"], f"Chapter {number} has an inverted source range")
        for plate in chapter.get("plates", []):
            asset = ROOT / plate["asset"]
            check(asset.exists(), f"Missing plate asset: {plate['asset']}")
            check(asset.stat().st_size > 500 if asset.exists() else False, f"Empty plate asset: {plate['asset']}")
        if page.exists():
            html = page.read_text(encoding="utf-8")
            check('data-panel="read"' in html, f"Chapter {number} lacks a Read panel")
            check('data-panel="visuals"' in html, f"Chapter {number} lacks a Visuals panel")
            check('data-panel="recall"' in html, f"Chapter {number} lacks a Recall panel")
            check('data-read-toggle' in html, f"Chapter {number} lacks read tracking")
            check('class="reader prose"' in html, f"Chapter {number} lacks reader prose")
            check('source-card' in html, f"Chapter {number} lacks source traceability")
            check(len(re.findall(r"<p>", html)) >= 2, f"Chapter {number} has too little rendered prose")

    required = ["index.html", "atlas.html", "figures.html", "404.html", "assets/css/site.css", "assets/js/app.js", ".nojekyll"]
    for name in required:
        check((ROOT / name).exists(), f"Missing required file: {name}")

    atlas = (ROOT / "atlas.html").read_text(encoding="utf-8") if (ROOT / "atlas.html").exists() else ""
    check(atlas.count("data-chapter-card") == len(chapters), "Atlas does not contain one card per chapter")
    figures = (ROOT / "figures.html").read_text(encoding="utf-8") if (ROOT / "figures.html").exists() else ""
    check(figures.count("data-figure-tile") == meta.get("figure_captions", 0), "Figure gallery tile count does not match the dataset")

    search_path = ROOT / "data" / "search.json"
    check(search_path.exists(), "Missing data/search.json")
    if search_path.exists():
        search = json.loads(search_path.read_text(encoding="utf-8"))
        check(len(search.get("chapters", [])) == len(chapters), "Search index chapter count is incomplete")

    html_files = list(ROOT.glob("*.html")) + list((ROOT / "chapter").glob("*.html"))
    for html_path in html_files:
        html = html_path.read_text(encoding="utf-8")
        for phrase in ("TODO", "lorem ipsum"):
            check(phrase.lower() not in html.lower(), f"{html_path.relative_to(ROOT)} contains placeholder text: {phrase}")
        for attr, target in re.findall(r'(href|src)="([^"]+)"', html):
            target = target.strip()
            if not target or target.startswith(("#", "mailto:", "tel:", "http://", "https://", "data:")):
                continue
            split = urlsplit(target)
            if split.scheme or split.netloc:
                continue
            clean = unquote(split.path)
            if not clean:
                continue
            resolved = (html_path.parent / clean).resolve()
            try:
                resolved.relative_to(ROOT.resolve())
            except ValueError:
                errors.append(f"{html_path.relative_to(ROOT)} links outside the site: {target}")
                continue
            check(resolved.exists(), f"Broken {attr} in {html_path.relative_to(ROOT)}: {target}")
        for target in re.findall(r'data-lightbox-src="([^"]+)"', html):
            split = urlsplit(target)
            clean = unquote(split.path)
            resolved = (html_path.parent / clean).resolve()
            check(resolved.exists(), f"Broken lightbox asset in {html_path.relative_to(ROOT)}: {target}")

    return report()


def report() -> int:
    if errors:
        print(f"FAILED {len(errors)} of {checks} checks")
        for error in errors[:60]:
            print(f" - {error}")
        if len(errors) > 60:
            print(f" ... and {len(errors) - 60} more")
        return 1
    print(f"PASS: {checks} checks across 119 chapters, 19 sections, links, data, and plate assets.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
