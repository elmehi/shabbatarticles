"""
hebrew.py — Hebrew text detection and untranslated-Hebrew handling.

No python-bidi. No manual visual-order conversion. No chunking hacks.
RTL rendering is handled entirely by CSS direction:rtl in the HTML template.

This module:
1. Detects whether a block/text is Hebrew-dominant
2. Tags ContentBlocks with is_hebrew
3. Finds Hebrew runs in English articles that lack translations
4. Auto-translates them via the Anthropic API
"""

from __future__ import annotations

import html as _html_module
import os
import re
from typing import Optional

from .extract import BlockType, ContentBlock

# ---------------------------------------------------------------------------
# Character ranges
# ---------------------------------------------------------------------------

_HEBREW_CHARS = re.compile(r'[\u0590-\u05FF\uFB1D-\uFB4F]')

# A Hebrew "word" — one or more Hebrew characters (with optional nikud/diacritics)
_HEBREW_WORD = re.compile(r'[\u0590-\u05FF\uFB1D-\uFB4F][\u0590-\u05FF\uFB1D-\uFB4F\u0300-\u036F\u05B0-\u05C7]*')

# Translation markers that indicate Hebrew has already been translated/glossed
_TRANSLATION_MARKERS = re.compile(
    r'(?:'
    r'meaning[:\s]|'
    r'lit\.|'
    r'i\.e\.|'
    r'literally|'
    r'translated as|'
    r'which means|'
    r'meaning ".*?"|'
    r'\u2014\s*[A-Z]'   # em-dash followed by English (common gloss format)
    r')',
    re.I,
)

# Common Hebrew terms used in English Torah discourse — not considered "untranslated"
_KNOWN_TERMS = {
    'torah', 'talmud', 'shabbat', 'shabbos', 'halakha', 'halacha', 'mitzvah',
    'mitzvot', 'parasha', 'parsha', 'rambam', 'rashi', 'ramban', 'tosafot',
    'gemara', 'mishna', 'mishnah', 'tanakh', 'chumash', 'siddur', 'machzor',
    'pesach', 'sukkot', 'purim', 'chanukah', 'hanukkah', 'yom kippur',
    'rosh hashana', 'tisha beav', 'sefer', 'kodesh', 'kedusha', 'teshuva',
    'teshuvah', 'tzedakah', 'chesed', 'emet', 'kavod', 'kavvanah', 'daat',
    'emunah', 'bitachon', 'mussar', 'chassidut', 'hasidut',
}


# ---------------------------------------------------------------------------
# Detection
# ---------------------------------------------------------------------------

def is_hebrew(text: str) -> bool:
    """Return True if the text contains any Hebrew characters."""
    return bool(_HEBREW_CHARS.search(text))


def is_hebrew_dominant(text: str) -> bool:
    """Return True if >40% of alphabetic characters are Hebrew."""
    hebrew_count = sum(
        1 for c in text
        if '\u0590' <= c <= '\u05FF' or '\uFB1D' <= c <= '\uFB4F'
    )
    alpha_count = sum(
        1 for c in text
        if c.isalpha() or '\u0590' <= c <= '\u05FF' or '\uFB1D' <= c <= '\uFB4F'
    )
    return alpha_count > 0 and (hebrew_count / alpha_count) > 0.4


def tag_blocks(blocks: list[ContentBlock]) -> list[ContentBlock]:
    """Set is_hebrew on each block based on its text content."""
    for block in blocks:
        block.is_hebrew = is_hebrew_dominant(block.text)
    return blocks


# ---------------------------------------------------------------------------
# Untranslated Hebrew detection
# ---------------------------------------------------------------------------

def _extract_hebrew_runs(text: str) -> list[str]:
    """Extract contiguous sequences of Hebrew words (3+ words = a passage)."""
    runs = []
    words = text.split()
    current_run: list[str] = []

    for word in words:
        stripped = word.strip('.,;:!?()"\'')
        if _HEBREW_CHARS.search(stripped):
            current_run.append(stripped)
        else:
            if len(current_run) >= 3:
                runs.append(' '.join(current_run))
            current_run = []

    if len(current_run) >= 3:
        runs.append(' '.join(current_run))

    return runs


def _is_probably_translated(hebrew_run: str, surrounding_text: str) -> bool:
    """
    Return True if the Hebrew run appears to already be translated/glossed.

    Checks:
    - Is it just a single known term?
    - Does the surrounding context contain translation markers?
    - Is it inside parentheses (a source reference)?
    """
    # Single known term check
    clean = re.sub(r'[^\w\s]', '', hebrew_run).strip().lower()
    if clean in _KNOWN_TERMS:
        return True

    # Check if run is inside parentheses in the original text (source citation)
    escaped = re.escape(hebrew_run)
    if re.search(r'\(' + escaped + r'[^)]*\)', surrounding_text):
        return True

    # Check for translation markers in a window around the run
    run_pos = surrounding_text.find(hebrew_run)
    if run_pos >= 0:
        window_start = max(0, run_pos - 100)
        window_end = min(len(surrounding_text), run_pos + len(hebrew_run) + 100)
        window = surrounding_text[window_start:window_end]
        if _TRANSLATION_MARKERS.search(window):
            return True

    return False


def find_untranslated(blocks: list[ContentBlock]) -> list[tuple[ContentBlock, list[str]]]:
    """
    Find ContentBlocks that contain untranslated Hebrew runs.

    Returns list of (block, [hebrew_run, ...]) for blocks with untranslated Hebrew.
    Only examines non-Hebrew-dominant blocks (English articles with embedded Hebrew).
    """
    results = []
    for block in blocks:
        if block.is_hebrew:
            # Fully Hebrew block — RTL rendering handles it, not "untranslated"
            continue
        if not is_hebrew(block.text):
            continue
        if block.type in (BlockType.FOOTNOTE, BlockType.ENDMATTER):
            continue

        runs = _extract_hebrew_runs(block.text)
        untranslated = [
            r for r in runs
            if not _is_probably_translated(r, block.text)
        ]
        if untranslated:
            results.append((block, untranslated))

    return results


# ---------------------------------------------------------------------------
# Auto-translation via Anthropic API
# ---------------------------------------------------------------------------

def translate_hebrew_runs(
    runs: list[str],
    context: Optional[str] = None,
    api_key: Optional[str] = None,
) -> dict[str, str]:
    """
    Translate a list of Hebrew text runs using the Anthropic API.

    Returns dict mapping hebrew_run → english_translation.
    Silently returns empty dict if ANTHROPIC_API_KEY is not set.
    """
    key = api_key or os.environ.get('ANTHROPIC_API_KEY', '')
    if not key:
        return {}

    try:
        import anthropic
    except ImportError:
        print('  Warning: anthropic package not installed, skipping translation. '
              'Run: pip install anthropic', flush=True)
        return {}

    model = os.environ.get('SHABBAT_TRANSLATE_MODEL', 'claude-haiku-4-5-20251001')
    client = anthropic.Anthropic(api_key=key)

    runs_block = '\n'.join(f'- {r}' for r in runs)
    context_block = f'\n\nArticle context:\n{context[:500]}' if context else ''

    prompt = (
        f'Translate these Hebrew passages into English. '
        f'These appear in a Torah/academic article. '
        f'Provide concise, scholarly translations (not paraphrases).{context_block}\n\n'
        f'Hebrew passages to translate:\n{runs_block}\n\n'
        f'Respond with ONLY a JSON object mapping each Hebrew passage to its English translation. '
        f'Example: {{"הַתּוֹרָה": "the Torah", "בְּרֵאשִׁית": "In the beginning"}}'
    )

    import json
    try:
        response = client.messages.create(
            model=model,
            max_tokens=1024,
            messages=[{'role': 'user', 'content': prompt}],
        )
        text = response.content[0].text.strip()
        # Extract JSON even if wrapped in markdown code block
        match = re.search(r'\{.*\}', text, re.DOTALL)
        if match:
            parsed = json.loads(match.group())
            if isinstance(parsed, dict):
                return parsed
        print(f'  Warning: translation response contained no JSON object', flush=True)
    except json.JSONDecodeError as exc:
        print(f'  Warning: translation response was not valid JSON: {exc}', flush=True)
    except Exception as exc:
        print(f'  Warning: translation failed: {exc}', flush=True)

    return {}


def apply_translations(
    blocks: list[ContentBlock],
    translations: dict[str, str],
) -> list[ContentBlock]:
    """
    Insert translations inline as parenthetical glosses.

    E.g. "...קְדֻשַּׁת הַיּוֹם..." →
         "...קְדֻשַּׁת הַיּוֹם (kedushah of the day)..."
    """
    result = []
    for block in blocks:
        if not is_hebrew(block.text):
            result.append(block)
            continue

        new_html = block.html
        new_text = block.text
        for hebrew, english in translations.items():
            if hebrew in new_text:
                gloss = f' <span class="translation">({_html_module.escape(english)})</span>'
                new_html = new_html.replace(hebrew, hebrew + gloss)
                new_text = new_text.replace(hebrew, f'{hebrew} ({english})')

        result.append(ContentBlock(
            type=block.type,
            text=new_text,
            html=new_html,
            is_hebrew=block.is_hebrew,
            is_source_citation=block.is_source_citation,
            is_endmatter=block.is_endmatter,
        ))
    return result


# ---------------------------------------------------------------------------
# Mixed-content span wrapping
# ---------------------------------------------------------------------------

# Split text at Hebrew/non-Hebrew boundaries for span-level RTL wrapping
_SEGMENT = re.compile(
    r'([\u0590-\u05FF\uFB1D-\uFB4F]'
    r'(?:[\u0590-\u05FF\uFB1D-\uFB4F\u0300-\u036F\u05B0-\u05C7'
    r'\u200B-\u200F\s\d:.,;!?()\[\]\-\u2014\u2013'
    r'\'\"\u2018\u2019\u201C\u201D\u05F3\u05F4]*'
    r'[\u0590-\u05FF\uFB1D-\uFB4F])?)'
)


def wrap_hebrew_spans(html: str) -> str:
    """
    Wrap Hebrew runs in <span dir="rtl" lang="he"> for mixed-content paragraphs.

    This is only needed for paragraphs that are NOT Hebrew-dominant — those get
    dir="rtl" on the whole <p>. For mixed paragraphs, individual Hebrew runs
    need to be marked so Pango/WeasyPrint applies BiDi correctly.

    Processes only text nodes (splits at HTML tag boundaries first) so Hebrew
    characters inside tag attributes or comments are never matched.
    """
    if not _HEBREW_CHARS.search(html):
        return html

    # Split at HTML tag boundaries: [text, <tag>, text, <tag>, ...]
    # re.split with a capturing group interleaves tags and text nodes.
    nodes = re.split(r'(<[^>]+>)', html)
    result = []
    for node in nodes:
        if node.startswith('<'):
            # HTML tag — pass through unchanged
            result.append(node)
        elif _HEBREW_CHARS.search(node):
            # Text node containing Hebrew — wrap individual Hebrew runs
            for seg in _SEGMENT.split(node):
                if seg and _HEBREW_CHARS.search(seg):
                    result.append(f'<span dir="rtl" lang="he">{seg}</span>')
                else:
                    result.append(seg)
        else:
            result.append(node)
    return ''.join(result)
