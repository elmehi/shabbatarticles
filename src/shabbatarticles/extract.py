"""
extract.py — HTML → list[ContentBlock]

Extracts structured content from article HTML. Produces ContentBlock objects
that preserve inline HTML (so <em>Rambam</em>'s stays as-is, not "Rambam ' s").

No markdown intermediate format. No get_text(separator=' ') apostrophe bugs.
"""

from __future__ import annotations

import html as _html_module
import re
from copy import deepcopy as _deepcopy
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from bs4 import BeautifulSoup, Tag


class BlockType(Enum):
    TITLE = "title"
    AUTHOR = "author"
    HEADING = "heading"
    SUBHEADING = "subheading"
    PARAGRAPH = "paragraph"
    BLOCKQUOTE = "blockquote"
    LIST_ITEM = "list_item"
    FOOTNOTE = "footnote"
    ENDMATTER = "endmatter"


@dataclass
class ContentBlock:
    type: BlockType
    # Plain text (for logic: Hebrew detection, merging, skip patterns)
    text: str
    # Inner HTML with inline tags preserved (for rendering)
    html: str
    is_hebrew: bool = False
    is_source_citation: bool = False
    is_endmatter: bool = False


# ---------------------------------------------------------------------------
# Skip patterns — boilerplate lines to discard
# ---------------------------------------------------------------------------

_SKIP = re.compile(
    r'^('
    r'\(?Translated by |'
    r'This website is |'
    r'constantly being improved|'
    r'Powered by|'
    r'Find us on |'
    r'\[email\s*protected\]|'
    r'Tel\. 972|Fax 972|'
    r'To submit a comment|'
    r'logged-in|'
    r'Studies in |Lesson \d|'
    r'Text file|\.docx|\.pdf|'
    r'share this|copy link|'
    r'Tanakh$|'
    r'\d{2}\.\d{2}\.\d{4}$'
    r')',
    re.I,
)

# Paragraphs ending with a source citation in parentheses
_SOURCE_REF = re.compile(
    r'\(\s*('
    r'Bereishit|Shemot|Vayikra|Bamidbar|Devarim|'
    r'Yehoshua|Shoftim|Shmuel|Melakhim|Yeshayahu|Yirmiyahu|Yechezkel|'
    r'Hoshea|Yoel|Amos|Ovadya|Yona|Mikha|Nachum|Chavakuk|Tzefanya|Chaggai|Zekharya|Malakhi|'
    r'Tehillim|Mishlei|Iyov|Shir Ha-?Shirim|Rut|Eikha|Kohelet|Esther|Daniel|Ezra|Nechemya|'
    r'Divrei Ha-?Yamim|'
    r'Bava Kama|Bava Metzia|Bava Batra|Sanhedrin|Makkot|Shevuot|Avoda Zara|'
    r'Berakhot|Shabbat|Eruvin|Pesachim|Yoma|Sukka|Beitza|Rosh Ha-?Shana|Taanit|Megilla|'
    r'Moed Katan|Chagiga|Yevamot|Ketubot|Nedarim|Nazir|Sota|Gittin|Kiddushin|'
    r'Bekhorot|Arakhin|Temura|Keritot|Meila|Nidda|Zevachim|Menachot|Chullin|'
    r'Ramban|Rambam|Rashi|Rashbam|Tosafot|Ibn Ezra|Sforno|Radak|Abarbanel|'
    r'Josephus|Antiquities|Responsa|Mekhilta|Sifrei|Sifra|Midrash|'
    r'Mishna|Tosefta|Yerushalmi|'
    r'\d+[:.]\d+'
    r')[^)]*\)\s*$',
    re.I,
)

_ENDMATTER_TRIGGERS = re.compile(
    r'^(further study|questions for|for further|footnotes|\(c\) yeshivat)',
    re.I,
)

_HAS_HEBREW = re.compile(r'[\u0590-\u05FF]')
_HAS_HEBREW_EXT = re.compile(r'[\u0590-\u05FF\uFB1D-\uFB4F]')
_NUMBERED = re.compile(r'^\(?[0-9]+[)\.]\s')
_ALL_CAPS_HEADING = re.compile(r'^[A-Z][A-Z\s\d:.,\-\'\"]+$')
_ROMAN_PREFIX = re.compile(r'^([IVXLC]+)([.\)]\s+)(.*)')


# ---------------------------------------------------------------------------
# Inline HTML extraction — preserves <em>/<strong>/<a> without separator bugs
# ---------------------------------------------------------------------------

_ALLOWED_INLINE = frozenset({'em', 'strong', 'i', 'b', 'sup', 'sub'})


def _el_inner_html(el: Tag) -> str:
    """
    Return the inner HTML of an element with only safe inline tags kept.
    Removes <a> wrappers (keeps text), strips all other non-inline tags.
    Normalises whitespace without injecting separator spaces around punctuation.
    """
    el_copy = _deepcopy(el)

    # Unwrap <a> tags — keep text, drop href
    for a in el_copy.find_all('a'):
        a.replace_with(a.decode_contents())

    # Keep only em, strong, i, b, sup, sub — strip everything else
    for tag in el_copy.find_all(True):
        if tag.name not in _ALLOWED_INLINE:
            tag.replace_with(tag.decode_contents())
        else:
            # Strip all attributes from allowed tags (prevent XSS via onmouseover etc.)
            tag.attrs = {}

    html = el_copy.decode_contents()

    # Collapse runs of whitespace (including newlines from decode_contents)
    html = re.sub(r'\s+', ' ', html).strip()

    # Fix spaces inserted around apostrophes/quotes by whitespace normalisation
    # e.g. "Rambam ' s" → "Rambam's"
    html = re.sub(r"\s+(['\u2018\u2019])\s+", r'\1', html)
    # Normalise left curly quote used as apostrophe mid-word
    html = re.sub(r'(?<=\w)\u2018(?=\w)', '\u2019', html)
    # Fix spaces before punctuation
    html = re.sub(r'\s+([?.!,;:)\]])', r'\1', html)

    return html


def _el_plain_text(el: Tag) -> str:
    """Plain text from an element — used for logic (skip/source detection), not display."""
    return el.get_text(separator='', strip=True)


# ---------------------------------------------------------------------------
# Content container detection
# ---------------------------------------------------------------------------

def find_content(soup: BeautifulSoup) -> Tag:
    """Find the main article content container."""
    # Site-specific: etzion uses text-formatted divs
    for tf in soup.find_all('div', class_='text-formatted'):
        if len(tf.get_text(strip=True)) > 500:
            return tf

    candidates = [
        soup.find('div', class_='td-post-content'),
        soup.find('div', class_='entry-content'),
        soup.find('div', class_='post-content'),
        soup.find('div', class_='article-body'),
        soup.find('div', class_='node__content'),
        soup.find('article'),
        soup.find('main'),
    ]
    for c in candidates:
        if c and len(c.get_text(strip=True)) > 500:
            return c

    # Fallback: div with the most text (less reliable)
    best, best_len = soup.body or soup, 0
    for div in (soup.body or soup).find_all('div', recursive=True):
        t = len(div.get_text(strip=True))
        children = len(list(div.children))
        if 1000 < t < 100_000 and children > 3 and t > best_len:
            best, best_len = div, t
    return best


def extract_title_author(soup: BeautifulSoup) -> tuple[str, str]:
    """Extract (title, author) before junk elements are removed."""
    title = ''
    h1 = soup.find('h1')
    if h1:
        title = h1.get_text(strip=True)

    author = ''
    # Etzion
    for div in soup.find_all('div', class_='field--name-field-authors'):
        link = div.find('a')
        if link and link.get_text(strip=True):
            author = link.get_text(strip=True)
            break
    # Lehrhaus
    if not author:
        tag = soup.find('div', class_='td-author-name')
        if tag:
            author = tag.get_text(strip=True)
    # Generic byline
    if not author:
        tag = soup.find(['span', 'a', 'div', 'p'],
                        {'class': re.compile(r'byline|author|writer', re.I)})
        if tag:
            candidate = tag.get_text(strip=True)
            if len(candidate) < 80:
                author = candidate

    return title, author


# ---------------------------------------------------------------------------
# Block extraction
# ---------------------------------------------------------------------------

def _make_block(btype: BlockType, el: Tag, *, in_endmatter: bool = False) -> Optional[ContentBlock]:
    text = _el_plain_text(el)
    if not text or len(text) < 3:
        return None
    if _SKIP.search(text):
        return None

    html = _el_inner_html(el)
    is_src = bool(_SOURCE_REF.search(text))

    return ContentBlock(
        type=btype,
        text=text,
        html=html,
        is_hebrew=False,  # Set properly by hebrew.tag_blocks() later
        is_source_citation=is_src,
        is_endmatter=in_endmatter,
    )


def _is_numbered(text: str) -> bool:
    return bool(_NUMBERED.match(text))


def _smart_title_case(text: str) -> str:
    """Title-case ALL CAPS text, preserving Roman numeral prefixes."""
    m = _ROMAN_PREFIX.match(text)
    if m:
        return m.group(1) + m.group(2) + m.group(3).title()
    return text.title()


def extract_blocks(container: Tag) -> list[ContentBlock]:
    """Extract ContentBlocks from the article container."""
    blocks: list[ContentBlock] = []
    seen: set[str] = set()
    in_endmatter = False

    for el in container.find_all(
        ['h2', 'h3', 'h4', 'p', 'blockquote', 'li'], recursive=True
    ):
        tag = el.name
        text = _el_plain_text(el)

        if not text or len(text) < 3:
            continue

        # Skip <li> inside nav/tag lists
        if tag == 'li' and el.parent:
            parent_classes = el.parent.get('class') or []
            if any(c in ('links', 'field__items', 'tags') for c in parent_classes):
                continue

        # Deduplicate (blockquote text reappears in child <p>)
        if text in seen:
            continue
        seen.add(text)

        if _SKIP.search(text):
            continue

        # Detect endmatter boundary
        if not in_endmatter and _ENDMATTER_TRIGGERS.search(text):
            in_endmatter = True

        if in_endmatter:
            b = _make_block(BlockType.ENDMATTER, el, in_endmatter=True)
            if b:
                blocks.append(b)
            continue

        if tag == 'h2':
            b = _make_block(BlockType.HEADING, el)
        elif tag in ('h3', 'h4'):
            b = _make_block(BlockType.SUBHEADING, el)
        elif tag == 'blockquote':
            b = _make_block(BlockType.BLOCKQUOTE, el)
        elif tag == 'li':
            b = _make_block(BlockType.LIST_ITEM, el)
        else:
            # <p> — detect ALL CAPS headings
            if (
                text == text.upper()
                and text != text.lower()
                and len(text) < 80
                and not _is_numbered(text)
                and not text.startswith('FOOTNOTE')
                and not _HAS_HEBREW.search(text)
            ):
                html = _smart_title_case(text)
                blocks.append(ContentBlock(
                    type=BlockType.HEADING,
                    text=_smart_title_case(text),
                    html=_smart_title_case(text),
                    is_hebrew=False,
                ))
                continue

            # Detect footnote lines: [N] content
            if re.match(r'^\[\d+\]\s+\S', text):
                b = _make_block(BlockType.FOOTNOTE, el)
            else:
                b = _make_block(BlockType.PARAGRAPH, el)

        if b:
            blocks.append(b)

    # Fallback: if almost nothing found but container has text, split by double-newlines
    if len(blocks) < 3 and len(container.get_text(strip=True)) > 500:
        blocks = _fallback_text_blocks(container)

    return _merge_short_paragraphs(blocks)


def _fallback_text_blocks(container: Tag) -> list[ContentBlock]:
    """Fallback for containers with no structured tags — split raw text."""
    blocks = []
    raw = container.get_text(separator='\n')
    for chunk in re.split(r'\n\s*\n', raw):
        chunk = chunk.strip()
        if not chunk or len(chunk) < 3 or _SKIP.search(chunk):
            continue
        m = re.match(r'^(?:([IVXLC]+|[A-Z])[.\)]\s+)(.+)$', chunk)
        if m and len(chunk) < 120 and '.' not in m.group(2).rstrip('.'):
            btype = BlockType.HEADING
        else:
            btype = BlockType.PARAGRAPH
        blocks.append(ContentBlock(
            type=btype,
            text=chunk,
            html=_html_module.escape(chunk),
            is_hebrew=False,  # Set properly by hebrew.tag_blocks() later
            is_source_citation=bool(_SOURCE_REF.search(chunk)),
        ))
    return blocks


# ---------------------------------------------------------------------------
# Paragraph merging
# ---------------------------------------------------------------------------

def _is_plain(b: ContentBlock) -> bool:
    return b.type in (BlockType.PARAGRAPH,)


def _merge_short_paragraphs(blocks: list[ContentBlock], threshold: int = 180) -> list[ContentBlock]:
    """
    Merge consecutive short plain paragraphs that belong together.

    Many sites wrap each sentence in its own <p>. Merging produces proper
    flowing paragraphs in the PDF instead of single-sentence line breaks.

    Guards:
    - Never merge across Hebrew/non-Hebrew boundary
    - Never merge numbered items
    - Never merge if previous ends with ':'
    - Threshold: 180 chars (short sentence)
    """
    if not blocks:
        return blocks

    merged = [blocks[0]]
    for block in blocks[1:]:
        prev = merged[-1]
        # is_hebrew is set later by hebrew.tag_blocks(), so use the regex directly here
        # to avoid merging across Hebrew/Latin script boundaries.
        prev_has_hebrew = bool(_HAS_HEBREW_EXT.search(prev.text))
        block_has_hebrew = bool(_HAS_HEBREW_EXT.search(block.text))
        if (
            _is_plain(prev)
            and _is_plain(block)
            and len(prev.text) < threshold
            and not prev.text.rstrip().endswith(':')
            and prev_has_hebrew == block_has_hebrew
            and not _is_numbered(prev.text)
            and not _is_numbered(block.text)
        ):
            merged[-1] = ContentBlock(
                type=BlockType.PARAGRAPH,
                text=prev.text + ' ' + block.text,
                html=prev.html + ' ' + block.html,
                is_hebrew=prev.is_hebrew,
                is_source_citation=prev.is_source_citation or block.is_source_citation,
                is_endmatter=prev.is_endmatter,
            )
        else:
            merged.append(block)
    return merged


# ---------------------------------------------------------------------------
# Top-level entry point
# ---------------------------------------------------------------------------

def extract_article(html_bytes: bytes) -> tuple[str, str, list[ContentBlock]]:
    """
    Parse article HTML and return (title, author, blocks).

    html_bytes — raw HTTP response bytes so BeautifulSoup can detect encoding
    from <meta charset> tags (avoids requests' ISO-8859-1 default mangling Hebrew).
    """
    soup = BeautifulSoup(html_bytes, 'html.parser')

    # Extract author before removing header (author is often inside header/byline elements)
    # but extract title AFTER removing nav/header to avoid picking up site-branding <h1>s.
    _, author = extract_title_author(soup)

    # Remove navigation / chrome
    for tag in soup.find_all(['nav', 'footer', 'script', 'style',
                               'aside', 'header', 'form', 'iframe', 'noscript']):
        tag.decompose()

    # Now find the article title from the cleaned DOM
    title = ''
    h1 = soup.find('h1')
    if h1:
        title = h1.get_text(strip=True)

    container = find_content(soup)
    blocks = extract_blocks(container)

    return title, author, blocks
