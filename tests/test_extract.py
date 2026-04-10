"""
Tests for extract.py — each test targets a specific known bug.

These tests verify that the extraction pipeline produces correct output
without the apostrophe-spacing, punctuation-spacing, and merge bugs
present in the old article_to_pdf.py.
"""

import re

import pytest
from bs4 import BeautifulSoup

from shabbatarticles.extract import (
    BlockType,
    ContentBlock,
    extract_article,
    extract_blocks,
    extract_title_author,
    find_content,
    _el_inner_html,
    _merge_short_paragraphs,
)
from tests.conftest import make_soup, make_article_html


# ---------------------------------------------------------------------------
# _el_inner_html tests — the core of the formatting bug fixes
# ---------------------------------------------------------------------------

class TestElInnerHtml:
    """Test that inline HTML extraction avoids separator-space bugs."""

    def test_apostrophe_between_italic_tags(self):
        """<em>Rambam</em>'<em>s</em> — apostrophe has no surrounding spaces.

        We preserve <em> markup, so the output is <em>Rambam</em>'<em>s</em>,
        not <em>Rambam</em> ' <em>s</em> (the old get_text separator=' ' bug).
        """
        soup = make_soup("<p><em>Rambam</em>'<em>s</em> view</p>")
        el = soup.find('p')
        result = _el_inner_html(el)
        # No spaces around the apostrophe
        assert " ' " not in result
        assert "Rambam ' s" not in result
        # Apostrophe is directly adjacent to the closing tag (no space after </em>)
        assert re.search(r'Rambam</em>[^\s<]', result), f"Unexpected gap after </em>: {result}"

    def test_apostrophe_between_words(self):
        """Standard possessive: God's → God's"""
        soup = make_soup("<p>God's covenant with Abraham</p>")
        el = soup.find('p')
        result = _el_inner_html(el)
        assert "God's" in result
        assert "God ' s" not in result

    def test_no_space_before_question_mark(self):
        """HTML with spaces before ? should be cleaned up."""
        soup = make_soup("<p>Is this true ?</p>")
        el = soup.find('p')
        result = _el_inner_html(el)
        assert "true?" in result
        assert "true ?" not in result

    def test_no_space_before_comma(self):
        soup = make_soup("<p>First , second , third</p>")
        el = soup.find('p')
        result = _el_inner_html(el)
        assert "First," in result
        assert "First ," not in result

    def test_no_space_before_semicolon(self):
        soup = make_soup("<p>One thing ; another thing</p>")
        el = soup.find('p')
        result = _el_inner_html(el)
        assert "thing;" in result

    def test_italic_preserved(self):
        """<em> tags are preserved in inner HTML."""
        soup = make_soup("<p>The <em>Rambam</em> says</p>")
        el = soup.find('p')
        result = _el_inner_html(el)
        assert '<em>' in result
        assert 'Rambam' in result

    def test_strong_preserved(self):
        """<strong> tags are preserved."""
        soup = make_soup("<p><strong>Key point</strong>: this matters</p>")
        el = soup.find('p')
        result = _el_inner_html(el)
        assert '<strong>' in result

    def test_links_unwrapped(self):
        """<a> tags are unwrapped — text kept, href dropped."""
        soup = make_soup('<p>See <a href="http://example.com">this article</a> here</p>')
        el = soup.find('p')
        result = _el_inner_html(el)
        assert 'this article' in result
        assert 'href' not in result
        assert '<a' not in result

    def test_left_curly_apostrophe_normalized(self):
        """Left curly quote used as apostrophe (\u2018) → right curly (\u2019)."""
        soup = make_soup("<p>Israel\u2018s covenant</p>")
        el = soup.find('p')
        result = _el_inner_html(el)
        assert '\u2019' in result  # right curly
        assert '\u2018' not in result  # left curly gone

    def test_whitespace_collapsed(self):
        """Multiple spaces/newlines are collapsed to single space."""
        soup = make_soup("<p>Word   \n\n   another</p>")
        el = soup.find('p')
        result = _el_inner_html(el)
        assert 'Word another' in result
        assert '   ' not in result


# ---------------------------------------------------------------------------
# find_content tests — site-specific selectors
# ---------------------------------------------------------------------------

class TestFindContent:
    def test_etzion_text_formatted(self):
        """etzion.org.il uses div.text-formatted."""
        html = ('<html><body>'
                '<div class="text-formatted"><p>' + 'x' * 600 + '</p></div>'
                '</body></html>')
        soup = BeautifulSoup(html, 'html.parser')
        container = find_content(soup)
        assert 'text-formatted' in container.get('class', [])

    def test_lehrhaus_td_post_content(self):
        """thelehrhaus.com uses div.td-post-content."""
        html = ('<html><body>'
                '<div class="td-post-content"><p>' + 'x' * 600 + '</p></div>'
                '</body></html>')
        soup = BeautifulSoup(html, 'html.parser')
        container = find_content(soup)
        assert 'td-post-content' in container.get('class', [])

    def test_entry_content_fallback(self):
        """Generic entry-content div."""
        html = ('<html><body>'
                '<div class="entry-content"><p>' + 'x' * 600 + '</p></div>'
                '</body></html>')
        soup = BeautifulSoup(html, 'html.parser')
        container = find_content(soup)
        assert 'entry-content' in container.get('class', [])

    def test_prefers_text_formatted_over_entry_content(self):
        """text-formatted takes priority over entry-content when both present."""
        html = ('<html><body>'
                '<div class="entry-content"><p>' + 'x' * 600 + '</p></div>'
                '<div class="text-formatted"><p>' + 'x' * 600 + '</p></div>'
                '</body></html>')
        soup = BeautifulSoup(html, 'html.parser')
        container = find_content(soup)
        assert 'text-formatted' in container.get('class', [])


# ---------------------------------------------------------------------------
# extract_blocks tests
# ---------------------------------------------------------------------------

class TestExtractBlocks:
    def test_basic_paragraphs(self):
        soup = make_soup('<p>First paragraph here.</p><p>Second paragraph here.</p>')
        container = soup.find('body')
        blocks = extract_blocks(container)
        assert len(blocks) >= 1
        assert all(b.type == BlockType.PARAGRAPH for b in blocks)

    def test_headings_h2(self):
        soup = make_soup('<h2>Section One</h2><p>Content here.</p>')
        container = soup.find('body')
        blocks = extract_blocks(container)
        heading_blocks = [b for b in blocks if b.type == BlockType.HEADING]
        assert len(heading_blocks) == 1
        assert 'Section One' in heading_blocks[0].text

    def test_headings_h3(self):
        soup = make_soup('<h3>Subsection</h3><p>Content here.</p>')
        container = soup.find('body')
        blocks = extract_blocks(container)
        sub_blocks = [b for b in blocks if b.type == BlockType.SUBHEADING]
        assert len(sub_blocks) == 1

    def test_all_caps_heading_detection(self):
        """Short ALL CAPS paragraph is promoted to heading."""
        soup = make_soup('<p>THE BINDING OF ISAAC</p><p>Content here.</p>')
        container = soup.find('body')
        blocks = extract_blocks(container)
        heading_blocks = [b for b in blocks if b.type == BlockType.HEADING]
        assert len(heading_blocks) == 1

    def test_all_caps_long_not_heading(self):
        """Long ALL CAPS text (>80 chars) is NOT promoted to heading."""
        long_caps = 'X' * 90
        soup = make_soup(f'<p>{long_caps}</p>')
        container = soup.find('body')
        blocks = extract_blocks(container)
        heading_blocks = [b for b in blocks if b.type == BlockType.HEADING]
        assert len(heading_blocks) == 0

    def test_blockquote(self):
        soup = make_soup('<blockquote>A quoted passage here.</blockquote>')
        container = soup.find('body')
        blocks = extract_blocks(container)
        quote_blocks = [b for b in blocks if b.type == BlockType.BLOCKQUOTE]
        assert len(quote_blocks) == 1

    def test_list_items(self):
        soup = make_soup('<ul><li>First item here</li><li>Second item here</li></ul>')
        container = soup.find('body')
        blocks = extract_blocks(container)
        list_blocks = [b for b in blocks if b.type == BlockType.LIST_ITEM]
        assert len(list_blocks) == 2

    def test_skip_patterns_translator_credit(self):
        """'Translated by ...' lines are skipped."""
        soup = make_soup('<p>Translated by Reuven Ziegler</p><p>Real content here.</p>')
        container = soup.find('body')
        blocks = extract_blocks(container)
        texts = [b.text for b in blocks]
        assert not any('Translated by' in t for t in texts)

    def test_skip_patterns_powered_by(self):
        """'Powered by ...' lines are skipped."""
        soup = make_soup('<p>Powered by WordPress</p><p>Real content here.</p>')
        container = soup.find('body')
        blocks = extract_blocks(container)
        texts = [b.text for b in blocks]
        assert not any('Powered by' in t for t in texts)

    def test_nav_list_items_skipped(self):
        """<li> inside .links / .tags navigation lists are skipped."""
        soup = make_soup(
            '<ul class="links"><li>Sichot</li><li>EN</li></ul>'
            '<p>Real article content here.</p>'
        )
        container = soup.find('body')
        blocks = extract_blocks(container)
        texts = [b.text for b in blocks]
        assert 'Sichot' not in texts
        assert 'EN' not in texts

    def test_source_citation_detected(self):
        """Paragraph ending with (Bereishit 12:1) is marked as source citation."""
        soup = make_soup('<p>The verse is found in the text (Bereishit 12:1)</p>')
        container = soup.find('body')
        blocks = extract_blocks(container)
        assert len(blocks) == 1
        assert blocks[0].is_source_citation

    def test_source_citation_talmud(self):
        soup = make_soup('<p>As stated in the discussion (Sanhedrin 74a)</p>')
        container = soup.find('body')
        blocks = extract_blocks(container)
        assert blocks[0].is_source_citation

    def test_footnote_detected(self):
        """[N] text is detected as a footnote."""
        soup = make_soup('<p>[1] This is a footnote with content.</p>')
        container = soup.find('body')
        blocks = extract_blocks(container)
        assert any(b.type == BlockType.FOOTNOTE for b in blocks)

    def test_endmatter_detected(self):
        """'Further Study' triggers endmatter mode for it and all subsequent blocks."""
        soup = make_soup(
            '<p>Real content here for the article.</p>'
            '<p>Further Study</p>'
            '<p>This should be endmatter now.</p>'
        )
        container = soup.find('body')
        blocks = extract_blocks(container)
        endmatter = [b for b in blocks if b.is_endmatter]
        # Both the trigger line and the following paragraph should be endmatter
        assert len(endmatter) == 2
        assert any('Further Study' in b.text for b in endmatter)
        assert any('endmatter now' in b.text for b in endmatter)

    def test_deduplication(self):
        """Duplicate text (e.g. blockquote + child p) is deduplicated."""
        soup = make_soup(
            '<blockquote><p>Same text appears twice here.</p></blockquote>'
        )
        container = soup.find('body')
        blocks = extract_blocks(container)
        texts = [b.text for b in blocks]
        assert texts.count('Same text appears twice here.') == 1

    def test_hebrew_block_text_preserved(self):
        """Hebrew paragraph text is preserved correctly."""
        heb = 'בְּרֵאשִׁית בָּרָא אֱלֹהִים אֵת הַשָּׁמַיִם'
        soup = make_soup(f'<p>{heb}</p>')
        container = soup.find('body')
        blocks = extract_blocks(container)
        assert len(blocks) == 1
        assert 'בְּרֵאשִׁית' in blocks[0].text
        # is_hebrew is set by hebrew.tag_blocks(), not extract_blocks()
        assert blocks[0].is_hebrew is False

    def test_hebrew_block_tagged_after_tag_blocks(self):
        """Full pipeline: extract + tag_blocks correctly tags Hebrew blocks."""
        from shabbatarticles.hebrew import tag_blocks
        heb = 'בְּרֵאשִׁית בָּרָא אֱלֹהִים אֵת הַשָּׁמַיִם'
        html_bytes = make_article_html(f'<p>{heb}</p>')
        from shabbatarticles.extract import extract_article
        _, _, blocks = extract_article(html_bytes)
        blocks = tag_blocks(blocks)
        heb_blocks = [b for b in blocks if b.is_hebrew]
        assert len(heb_blocks) >= 1


# ---------------------------------------------------------------------------
# _merge_short_paragraphs tests
# ---------------------------------------------------------------------------

class TestMergeShortParagraphs:
    def _make_para(self, text: str, is_hebrew: bool = False) -> ContentBlock:
        return ContentBlock(
            type=BlockType.PARAGRAPH,
            text=text,
            html=text,
            is_hebrew=is_hebrew,
        )

    def test_short_paragraphs_merge(self):
        """Two short consecutive paragraphs merge into one."""
        blocks = [
            self._make_para('First sentence here.'),
            self._make_para('Second sentence continues.'),
        ]
        merged = _merge_short_paragraphs(blocks)
        assert len(merged) == 1
        assert 'First sentence' in merged[0].text
        assert 'Second sentence' in merged[0].text

    def test_long_paragraph_not_merged(self):
        """A paragraph at/over the threshold is NOT merged."""
        long_text = 'x' * 200
        blocks = [
            self._make_para(long_text),
            self._make_para('Short follow-up.'),
        ]
        merged = _merge_short_paragraphs(blocks)
        assert len(merged) == 2

    def test_no_merge_across_hebrew_boundary(self):
        """Hebrew paragraph is NOT merged with English paragraph."""
        heb = 'בְּרֵאשִׁית בָּרָא אֱלֹהִים'
        blocks = [
            self._make_para('English sentence here.', is_hebrew=False),
            self._make_para(heb, is_hebrew=True),
        ]
        merged = _merge_short_paragraphs(blocks)
        assert len(merged) == 2

    def test_no_merge_ending_with_colon(self):
        """Paragraph ending with ':' is NOT merged (introduces new topic)."""
        blocks = [
            self._make_para('The three main points are:'),
            self._make_para('First point here.'),
        ]
        merged = _merge_short_paragraphs(blocks)
        assert len(merged) == 2

    def test_no_merge_numbered_items(self):
        """Numbered items like '(1) ...' are NOT merged."""
        blocks = [
            self._make_para('(1) First numbered item.'),
            self._make_para('(2) Second numbered item.'),
        ]
        merged = _merge_short_paragraphs(blocks)
        assert len(merged) == 2

    def test_heading_not_merged(self):
        """Headings are never merged with paragraphs."""
        blocks = [
            ContentBlock(type=BlockType.HEADING, text='Section Title', html='Section Title'),
            self._make_para('First paragraph.'),
        ]
        merged = _merge_short_paragraphs(blocks)
        assert len(merged) == 2

    def test_two_hebrew_short_paragraphs_merge(self):
        """Two short consecutive Hebrew paragraphs DO merge."""
        heb1 = 'בְּרֵאשִׁית בָּרָא'
        heb2 = 'אֱלֹהִים אֵת הַשָּׁמַיִם'
        blocks = [
            self._make_para(heb1, is_hebrew=True),
            self._make_para(heb2, is_hebrew=True),
        ]
        merged = _merge_short_paragraphs(blocks)
        assert len(merged) == 1


# ---------------------------------------------------------------------------
# extract_title_author tests
# ---------------------------------------------------------------------------

class TestExtractTitleAuthor:
    def test_extracts_h1_title(self):
        html = b'<html><body><h1>Parshat Bereishit Analysis</h1></body></html>'
        soup = BeautifulSoup(html, 'html.parser')
        title, author = extract_title_author(soup)
        assert title == 'Parshat Bereishit Analysis'

    def test_etzion_author_selector(self):
        html = (b'<html><body>'
                b'<div class="field--name-field-authors"><a>Rav Chanoch Waxman</a></div>'
                b'</body></html>')
        soup = BeautifulSoup(html, 'html.parser')
        title, author = extract_title_author(soup)
        assert author == 'Rav Chanoch Waxman'

    def test_lehrhaus_author_selector(self):
        html = (b'<html><body>'
                b'<div class="td-author-name">Moshe Koppel</div>'
                b'</body></html>')
        soup = BeautifulSoup(html, 'html.parser')
        title, author = extract_title_author(soup)
        assert author == 'Moshe Koppel'

    def test_no_author_returns_empty(self):
        html = b'<html><body><h1>Title Only</h1></body></html>'
        soup = BeautifulSoup(html, 'html.parser')
        title, author = extract_title_author(soup)
        assert title == 'Title Only'
        assert author == ''


# ---------------------------------------------------------------------------
# extract_article (integration)
# ---------------------------------------------------------------------------

class TestExtractArticle:
    def test_full_pipeline(self):
        """Full extract_article call returns title, author, non-empty blocks."""
        html_bytes = make_article_html(
            '<p>This is the main article content about the Torah portion.</p>'
            '<p>It contains multiple paragraphs discussing the weekly reading.</p>',
            title='Parshat Test',
            author='Rabbi Tester',
        )
        title, author, blocks = extract_article(html_bytes)
        assert title == 'Parshat Test'
        assert author == 'Rabbi Tester'
        assert len(blocks) >= 1

    def test_nav_elements_removed(self):
        """nav/header/footer elements are stripped before extraction."""
        html_bytes = (
            b'<html><body>'
            b'<nav><a>Home</a><a>About</a></nav>'
            b'<div class="text-formatted">'
            b'<p>Real article content here.</p>'
            b'</div>'
            b'<footer>Copyright 2024</footer>'
            b'</body></html>'
        )
        title, author, blocks = extract_article(html_bytes)
        texts = ' '.join(b.text for b in blocks)
        assert 'Home' not in texts
        assert 'Copyright' not in texts
