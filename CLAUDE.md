# shabbatarticles — CLAUDE.md

## Project Overview

Python package that fetches Torah articles from the web and compiles them into
print-ready PDFs with correct Hebrew/RTL rendering.

## Architecture

```
URL → fetch.py → extract.py → hebrew.py → render.py → pdf.py → PDF
         |            |            |           |
      requests    ContentBlock  BiDi/trans  Jinja2 HTML   WeasyPrint
      Playwright  structured    detection   + CSS         (Pango RTL)
```

### Why WeasyPrint (not ReportLab)
ReportLab has no native BiDi/RTL support. The old script used python-bidi with
manual chunking — this caused reversed Hebrew lines, mid-word splits, and spacing
bugs. WeasyPrint uses Pango, which implements the Unicode BiDi Algorithm natively.
RTL is handled by CSS `direction: rtl` on Hebrew blocks. No manual BiDi code.

### Key Design Decisions
- **No markdown intermediate format** — old pipeline (HTML→markdown→parse→PDF)
  introduced formatting bugs at every stage. New pipeline: HTML → ContentBlocks
  → Jinja2 HTML → WeasyPrint PDF.
- **Preserve inline HTML** in ContentBlocks so `<em>Rambam</em>'s` renders as
  `Rambam's` not `Rambam ' s` (the old get_text(separator=' ') bug).
- **Hebrew detection per-block** — each ContentBlock has `is_hebrew` flag set
  by `hebrew.py`. RTL is applied at block level in the HTML template.

## Running Tests

```bash
pytest                            # all tests
pytest tests/test_extract.py -v  # specific module
pytest -k "apostrophe"           # by name
```

## CLI Usage

```bash
# Install (editable)
pip install -e ".[dev]"

# Generate PDF
python -m shabbatarticles output.pdf URL1 URL2 URL3

# Compact mode
python -m shabbatarticles --compact output.pdf URL1

# Aesthetic mode (default)
python -m shabbatarticles --aesthetic output.pdf URL1
```

## System Dependencies

WeasyPrint requires Pango:
```bash
brew install pango
```

## Target Sites

| Site | Selector | Notes |
|------|----------|-------|
| etzion.org.il | `div.text-formatted` | Author in `div.field--name-field-authors a` |
| thelehrhaus.com | `div.td-post-content` | Author in `div.td-author-name` |
| thetorah.com | `div.entry-content` | |
| rabbisacks.org | `div.post-content` | |
| cardozoacademy.org | `article` | |
