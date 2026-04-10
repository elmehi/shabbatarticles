"""
Tests for pdf.py — PDF generation integration tests.

These tests actually generate PDFs and verify they contain the expected content.
Requires: pdfplumber (for text extraction from PDFs), weasyprint + pango.
"""

import os
import tempfile

import pytest

from shabbatarticles.extract import BlockType, ContentBlock
from shabbatarticles.pdf import generate_pdf
from shabbatarticles.render import render_document


# Skip all tests if weasyprint is not available
pytest.importorskip('weasyprint', reason='weasyprint not installed (brew install pango required)')
pdfplumber = pytest.importorskip('pdfplumber', reason='pdfplumber not installed')


SIMPLE_ARTICLE = [
    ('Test Article', 'Test Author', [
        ContentBlock(
            type=BlockType.PARAGRAPH,
            text='This is a test paragraph with English content.',
            html='This is a test paragraph with English content.',
            is_hebrew=False,
        ),
    ])
]

HEBREW_ARTICLE = [
    ('מאמר בדיקה', 'מחבר בדיקה', [
        ContentBlock(
            type=BlockType.PARAGRAPH,
            text='בְּרֵאשִׁית בָּרָא אֱלֹהִים אֵת הַשָּׁמַיִם וְאֵת הָאָרֶץ',
            html='בְּרֵאשִׁית בָּרָא אֱלֹהִים אֵת הַשָּׁמַיִם וְאֵת הָאָרֶץ',
            is_hebrew=True,
        ),
    ])
]

MIXED_ARTICLE = [
    ('Mixed Content', 'Mixed Author', [
        ContentBlock(
            type=BlockType.PARAGRAPH,
            text='English introduction here.',
            html='English introduction here.',
            is_hebrew=False,
        ),
        ContentBlock(
            type=BlockType.PARAGRAPH,
            text='בְּרֵאשִׁית בָּרָא אֱלֹהִים',
            html='בְּרֵאשִׁית בָּרָא אֱלֹהִים',
            is_hebrew=True,
        ),
        ContentBlock(
            type=BlockType.PARAGRAPH,
            text='Back to English after Hebrew.',
            html='Back to English after Hebrew.',
            is_hebrew=False,
        ),
    ])
]


@pytest.fixture
def tmp_pdf(tmp_path):
    return str(tmp_path / 'test.pdf')


class TestPdfGeneration:
    def test_generates_without_error(self, tmp_pdf):
        """Basic smoke test: no exceptions during PDF generation."""
        html = render_document(SIMPLE_ARTICLE, mode='aesthetic')
        generate_pdf(html, tmp_pdf)
        assert os.path.exists(tmp_pdf)
        assert os.path.getsize(tmp_pdf) > 1000

    def test_generates_compact_mode(self, tmp_pdf):
        html = render_document(SIMPLE_ARTICLE, mode='compact')
        generate_pdf(html, tmp_pdf)
        assert os.path.exists(tmp_pdf)
        assert os.path.getsize(tmp_pdf) > 1000

    def test_hebrew_pdf_contains_hebrew_chars(self, tmp_pdf):
        """PDF generated from Hebrew content contains Hebrew characters."""
        html = render_document(HEBREW_ARTICLE, mode='aesthetic')
        generate_pdf(html, tmp_pdf)

        with pdfplumber.open(tmp_pdf) as pdf:
            all_text = ''
            for page in pdf.pages:
                all_text += (page.extract_text() or '')

        # Hebrew Unicode block — verify meaningful quantity rendered
        hebrew_chars = [c for c in all_text if '\u0590' <= c <= '\u05FF']
        assert len(hebrew_chars) >= 5, (
            f'Only {len(hebrew_chars)} Hebrew chars found in PDF (expected ≥5). '
            f'Extracted: {repr(all_text[:200])}'
        )

    def test_english_pdf_contains_english_text(self, tmp_pdf):
        """PDF generated from English content contains the expected text."""
        html = render_document(SIMPLE_ARTICLE, mode='aesthetic')
        generate_pdf(html, tmp_pdf)

        with pdfplumber.open(tmp_pdf) as pdf:
            all_text = ''
            for page in pdf.pages:
                all_text += (page.extract_text() or '')

        assert 'Test Article' in all_text
        assert 'Test Author' in all_text

    def test_multi_article_pdf_has_multiple_pages(self, tmp_pdf):
        """PDF with two articles has at least 2 pages (one per article)."""
        two_articles = SIMPLE_ARTICLE + MIXED_ARTICLE
        html = render_document(two_articles, mode='compact')
        generate_pdf(html, tmp_pdf)

        with pdfplumber.open(tmp_pdf) as pdf:
            assert len(pdf.pages) >= 2

    def test_mixed_content_pdf_generates(self, tmp_pdf):
        """PDF with mixed Hebrew/English content generates without error."""
        html = render_document(MIXED_ARTICLE, mode='aesthetic')
        generate_pdf(html, tmp_pdf)
        assert os.path.exists(tmp_pdf)
        assert os.path.getsize(tmp_pdf) > 1000
