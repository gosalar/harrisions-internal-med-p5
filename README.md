# The Contagion Codex — Harrison’s Part 5

A self-contained static study site for **Harrison’s Principles of Internal Medicine, 22e, Part 5: Infectious Diseases**, chapters 124–242.

## What is included

- 119 chapter pages with complete extracted text.
- 19 section routes and a searchable atlas.
- 356 figure captions with rendered source-page plates.
- 289 table captions with source-page visual plates.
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
