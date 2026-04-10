"""
render.py — ContentBlocks → HTML document via Jinja2.

The rendered HTML is what WeasyPrint turns into a PDF. Because the intermediate
format is real HTML, RTL is handled by CSS direction:rtl — no BiDi workarounds.
"""

from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, TemplateNotFound

from .extract import BlockType, ContentBlock
from .hebrew import is_hebrew_dominant, wrap_hebrew_spans

_TEMPLATES_DIR = Path(__file__).parent / 'templates'
_STYLES_DIR = Path(__file__).parent / 'styles'


def _jinja_env() -> Environment:
    env = Environment(
        loader=FileSystemLoader(str(_TEMPLATES_DIR)),
        autoescape=True,
    )
    return env


def _prepare_block_html(block: ContentBlock) -> str:
    """
    Return the final HTML string for a block's content.

    - Fully Hebrew blocks: returned as-is (dir="rtl" goes on the wrapper element)
    - Mixed blocks (English with Hebrew runs): wrap Hebrew spans
    - Pure English: returned as-is
    """
    if block.is_hebrew:
        return block.html
    if is_hebrew_dominant(block.text):
        return block.html
    # Mixed: wrap individual Hebrew runs for Pango BiDi
    return wrap_hebrew_spans(block.html)


def render_article(
    title: str,
    author: str,
    blocks: list[ContentBlock],
    mode: str = 'aesthetic',
) -> str:
    """Render a single article to an HTML string (without <html>/<body> wrapper)."""
    prepared = []
    for block in blocks:
        prepared.append({
            'type': block.type.value,
            'html': _prepare_block_html(block),
            'is_hebrew': block.is_hebrew,
            'is_source_citation': block.is_source_citation,
            'is_endmatter': block.is_endmatter,
        })

    env = _jinja_env()
    try:
        tmpl = env.get_template('article.html')
    except TemplateNotFound:
        raise FileNotFoundError(
            f'Template not found: article.html (expected in {_TEMPLATES_DIR})'
        )
    return tmpl.render(
        title=title,
        author=author,
        blocks=prepared,
        mode=mode,
    )


def render_document(
    articles: list[tuple[str, str, list[ContentBlock]]],
    mode: str = 'aesthetic',
) -> str:
    """
    Render a full multi-article document to a complete HTML string.

    articles: list of (title, author, blocks)
    """
    css_path = _STYLES_DIR / f'{mode}.css'
    if not css_path.exists():
        raise FileNotFoundError(
            f'Stylesheet not found: {css_path}. Valid modes: aesthetic, compact.'
        )
    css = css_path.read_text(encoding='utf-8')

    article_htmls = [
        render_article(title, author, blocks, mode)
        for title, author, blocks in articles
    ]

    env = _jinja_env()
    try:
        tmpl = env.get_template('document.html')
    except TemplateNotFound:
        raise FileNotFoundError(
            f'Template not found: document.html (expected in {_TEMPLATES_DIR})'
        )
    return tmpl.render(
        articles=article_htmls,
        css=css,
        mode=mode,
    )
