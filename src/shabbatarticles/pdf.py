"""
pdf.py — HTML → PDF via WeasyPrint.

WeasyPrint uses Pango for text layout, which implements the Unicode BiDi Algorithm
natively. CSS direction:rtl on Hebrew blocks is all that's needed — no manual
BiDi conversion, no chunking, no python-bidi.
"""

from __future__ import annotations

from pathlib import Path


def generate_pdf(html: str, output_path: str | Path) -> None:
    """
    Render an HTML string to a PDF file using WeasyPrint.

    The CSS is embedded in the HTML (rendered by render.py), so no extra
    stylesheets are needed here.
    """
    try:
        import weasyprint
    except ImportError as exc:
        raise RuntimeError(
            'WeasyPrint is not installed. Run: pip install weasyprint\n'
            'Also required: brew install pango'
        ) from exc

    output_path = str(output_path)
    doc = weasyprint.HTML(string=html)
    doc.write_pdf(output_path)
    print(f'PDF created: {output_path}')
