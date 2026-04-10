"""
Tests for render.py — inspect HTML output directly.

This is the key advantage of the HTML intermediate format: we can assert
on the rendered HTML before it hits WeasyPrint, making RTL correctness
easy to verify without generating a PDF.
"""

import pytest
from bs4 import BeautifulSoup

from shabbatarticles.extract import BlockType, ContentBlock
from shabbatarticles.render import render_article, render_document


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _blocks(*items: tuple) -> list[ContentBlock]:
    """Quickly build a list of ContentBlocks from (type, text, is_hebrew) tuples."""
    result = []
    for item in items:
        btype, text = item[0], item[1]
        is_heb = item[2] if len(item) > 2 else False
        result.append(ContentBlock(
            type=btype, text=text, html=text, is_hebrew=is_heb
        ))
    return result


def parse(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, 'html.parser')


# ---------------------------------------------------------------------------
# RTL tests — the most important ones
# ---------------------------------------------------------------------------

class TestRTLRendering:
    def test_hebrew_paragraph_has_rtl_class(self):
        """Hebrew-dominant paragraph gets class="body-text rtl"."""
        heb = 'בְּרֵאשִׁית בָּרָא אֱלֹהִים'
        blocks = _blocks((BlockType.PARAGRAPH, heb, True))
        html = render_article('Title', 'Author', blocks)
        soup = parse(html)
        para = soup.find('p', class_='body-text')
        assert para is not None
        assert 'rtl' in para.get('class', [])

    def test_english_paragraph_no_rtl(self):
        """English paragraph does NOT get rtl class."""
        blocks = _blocks((BlockType.PARAGRAPH, 'Pure English text here.', False))
        html = render_article('Title', 'Author', blocks)
        soup = parse(html)
        para = soup.find('p', class_='body-text')
        assert para is not None
        assert 'rtl' not in para.get('class', [])

    def test_hebrew_heading_has_rtl(self):
        """Hebrew heading gets rtl class."""
        heb = 'פרשת בראשית'
        blocks = _blocks((BlockType.HEADING, heb, True))
        html = render_article('Title', 'Author', blocks)
        soup = parse(html)
        heading = soup.find('h2')
        assert heading is not None
        assert 'rtl' in heading.get('class', [])

    def test_hebrew_blockquote_has_rtl(self):
        """Hebrew blockquote gets rtl class."""
        heb = 'וַיֹּאמֶר אֱלֹהִים יְהִי אוֹר וַיְהִי אוֹר'
        blocks = _blocks((BlockType.BLOCKQUOTE, heb, True))
        html = render_article('Title', 'Author', blocks)
        soup = parse(html)
        bq = soup.find('blockquote')
        assert bq is not None
        assert 'rtl' in bq.get('class', [])

    def test_mixed_paragraph_has_rtl_spans(self):
        """Mixed paragraph has <span dir="rtl"> around Hebrew runs; English text preserved."""
        # is_hebrew=False (not dominant), but contains Hebrew
        text = 'The verse בְּרֵאשִׁית begins here.'
        block = ContentBlock(
            type=BlockType.PARAGRAPH,
            text=text,
            html=text,
            is_hebrew=False,
        )
        html = render_article('Title', 'Author', [block])
        soup = parse(html)
        rtl_spans = soup.find_all('span', attrs={'dir': 'rtl'})
        assert len(rtl_spans) >= 1
        assert any('בְּרֵאשִׁית' in span.get_text() for span in rtl_spans)
        # English text must survive intact outside the RTL spans
        para = soup.find('p', class_='body-text')
        full_text = para.get_text()
        assert 'The verse' in full_text
        assert 'begins here.' in full_text


# ---------------------------------------------------------------------------
# Structure tests
# ---------------------------------------------------------------------------

class TestDocumentStructure:
    def test_title_renders_as_h1(self):
        html = render_article('My Article Title', 'Author Name', [])
        soup = parse(html)
        h1 = soup.find('h1', class_='article-title')
        assert h1 is not None
        assert 'My Article Title' in h1.get_text()

    def test_author_renders(self):
        html = render_article('Title', 'Rav Chanoch Waxman', [])
        soup = parse(html)
        author_p = soup.find('p', class_='article-author')
        assert author_p is not None
        assert 'Rav Chanoch Waxman' in author_p.get_text()

    def test_no_author_no_author_element(self):
        html = render_article('Title', '', [])
        soup = parse(html)
        author_p = soup.find('p', class_='article-author')
        assert author_p is None

    def test_heading_renders_as_h2(self):
        blocks = _blocks((BlockType.HEADING, 'Section One', False))
        html = render_article('Title', 'Author', blocks)
        soup = parse(html)
        h2 = soup.find('h2', class_='section-heading')
        assert h2 is not None
        assert 'Section One' in h2.get_text()

    def test_subheading_renders_as_h3(self):
        blocks = _blocks((BlockType.SUBHEADING, 'Subsection', False))
        html = render_article('Title', 'Author', blocks)
        soup = parse(html)
        h3 = soup.find('h3', class_='subsection-heading')
        assert h3 is not None

    def test_blockquote_renders(self):
        blocks = _blocks((BlockType.BLOCKQUOTE, 'A quoted passage.', False))
        html = render_article('Title', 'Author', blocks)
        soup = parse(html)
        bq = soup.find('blockquote')
        assert bq is not None

    def test_source_citation_has_class(self):
        block = ContentBlock(
            type=BlockType.PARAGRAPH,
            text='The text (Bereishit 12:1)',
            html='The text (Bereishit 12:1)',
            is_source_citation=True,
        )
        html = render_article('Title', 'Author', [block])
        soup = parse(html)
        # Source citations render as blockquotes
        bq = soup.find('blockquote', class_='source-citation')
        assert bq is not None

    def test_footnote_renders(self):
        blocks = _blocks((BlockType.FOOTNOTE, '[1] This is a footnote.', False))
        html = render_article('Title', 'Author', blocks)
        soup = parse(html)
        fn = soup.find('p', class_='footnote')
        assert fn is not None

    def test_list_item_renders(self):
        blocks = _blocks((BlockType.LIST_ITEM, 'A list item here.', False))
        html = render_article('Title', 'Author', blocks)
        soup = parse(html)
        li = soup.find('li')
        assert li is not None


# ---------------------------------------------------------------------------
# Multi-article document
# ---------------------------------------------------------------------------

class TestDocumentRendering:
    def test_full_document_is_valid_html(self):
        articles = [
            ('Article 1', 'Author A', _blocks(
                (BlockType.PARAGRAPH, 'Content of article one.', False)
            )),
            ('Article 2', 'Author B', _blocks(
                (BlockType.PARAGRAPH, 'Content of article two.', False)
            )),
        ]
        html = render_document(articles, mode='aesthetic')
        soup = parse(html)
        assert soup.find('html') is not None
        assert soup.find('body') is not None

    def test_multi_article_page_breaks(self):
        """Second article has page-break class."""
        articles = [
            ('Article 1', 'Author A', []),
            ('Article 2', 'Author B', []),
        ]
        html = render_document(articles, mode='aesthetic')
        soup = parse(html)
        articles_el = soup.find_all('article')
        assert len(articles_el) == 2
        assert 'page-break' in articles_el[1].get('class', [])

    def test_first_article_no_page_break(self):
        """First article does NOT have page-break class."""
        articles = [('Article 1', 'Author A', [])]
        html = render_document(articles, mode='aesthetic')
        soup = parse(html)
        first = soup.find('article')
        assert 'page-break' not in first.get('class', [])

    def test_css_embedded_in_document(self):
        """CSS is embedded in <style> tag in the document."""
        html = render_document([('T', 'A', [])], mode='aesthetic')
        soup = parse(html)
        style = soup.find('style')
        assert style is not None
        assert len(style.get_text()) > 100  # has actual CSS

    def test_aesthetic_mode_has_ornamental_divider(self):
        """Aesthetic mode includes the ornamental divider after author."""
        articles = [('Title', 'Author', [])]
        html = render_document(articles, mode='aesthetic')
        assert 'ornamental-divider' in html

    def test_compact_mode_has_hr(self):
        """Compact mode uses an <hr> instead of ornamental divider."""
        articles = [('Title', 'Author', [])]
        html = render_document(articles, mode='compact')
        soup = parse(html)
        assert soup.find('hr') is not None

    def test_charset_meta_present(self):
        """Document has UTF-8 charset meta tag (critical for Hebrew)."""
        html = render_document([('T', 'A', [])], mode='aesthetic')
        assert 'charset' in html.lower()
        assert 'utf-8' in html.lower()
