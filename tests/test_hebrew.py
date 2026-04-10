"""
Tests for hebrew.py — Hebrew detection, untranslated-passage detection,
span wrapping for mixed content.
"""

from unittest.mock import MagicMock, patch

import pytest

from shabbatarticles.extract import BlockType, ContentBlock
from shabbatarticles.hebrew import (
    find_untranslated,
    is_hebrew,
    is_hebrew_dominant,
    translate_hebrew_runs,
    tag_blocks,
    wrap_hebrew_spans,
    apply_translations,
)


# ---------------------------------------------------------------------------
# is_hebrew / is_hebrew_dominant
# ---------------------------------------------------------------------------

class TestIsHebrew:
    def test_pure_hebrew(self):
        assert is_hebrew('בְּרֵאשִׁית') is True

    def test_pure_english(self):
        assert is_hebrew('The Torah portion') is False

    def test_mixed(self):
        assert is_hebrew('The verse בְּרֵאשִׁית begins the Torah') is True

    def test_empty(self):
        assert is_hebrew('') is False


class TestIsHebrewDominant:
    def test_pure_hebrew_dominant(self):
        assert is_hebrew_dominant('בְּרֵאשִׁית בָּרָא אֱלֹהִים') is True

    def test_pure_english_not_dominant(self):
        assert is_hebrew_dominant('The Torah portion this week') is False

    def test_majority_hebrew_dominant(self):
        """60% Hebrew chars → dominant."""
        heb = 'אאאאאא'
        eng = 'abcd'
        assert is_hebrew_dominant(heb + eng) is True

    def test_minority_hebrew_not_dominant(self):
        """One Hebrew word in long English text → not dominant."""
        text = 'This is a long English article about Torah ' * 5 + 'שמות'
        assert is_hebrew_dominant(text) is False

    def test_forty_percent_threshold(self):
        """Exactly at 40% (not strictly > 40%) → NOT dominant."""
        heb = 'א' * 4
        eng = 'a' * 6
        result = is_hebrew_dominant(heb + eng)
        assert result is False  # 40% is not > 40%; threshold is strict

    def test_just_over_threshold(self):
        heb = 'א' * 5
        eng = 'a' * 7
        result = is_hebrew_dominant(heb + eng)
        assert result is True  # ~42% > 40%

    def test_empty_string(self):
        assert is_hebrew_dominant('') is False


# ---------------------------------------------------------------------------
# tag_blocks
# ---------------------------------------------------------------------------

class TestTagBlocks:
    def _block(self, text: str) -> ContentBlock:
        return ContentBlock(type=BlockType.PARAGRAPH, text=text, html=text)

    def test_tags_hebrew_block(self):
        blocks = [self._block('בְּרֵאשִׁית בָּרָא אֱלֹהִים אֵת הַשָּׁמַיִם')]
        tagged = tag_blocks(blocks)
        assert tagged[0].is_hebrew is True

    def test_tags_english_block(self):
        blocks = [self._block('The Torah portion discusses creation.')]
        tagged = tag_blocks(blocks)
        assert tagged[0].is_hebrew is False

    def test_mixed_article_tags_correctly(self):
        blocks = [
            self._block('This is an English introduction.'),
            self._block('בְּרֵאשִׁית בָּרָא אֱלֹהִים אֵת הַשָּׁמַיִם וְאֵת הָאָרֶץ'),
            self._block('Back to English analysis.'),
        ]
        tagged = tag_blocks(blocks)
        assert tagged[0].is_hebrew is False
        assert tagged[1].is_hebrew is True
        assert tagged[2].is_hebrew is False


# ---------------------------------------------------------------------------
# find_untranslated
# ---------------------------------------------------------------------------

class TestFindUntranslated:
    def _para(self, text: str, is_hebrew: bool = False) -> ContentBlock:
        return ContentBlock(
            type=BlockType.PARAGRAPH,
            text=text,
            html=text,
            is_hebrew=is_hebrew,
        )

    def test_finds_untranslated_hebrew_run(self):
        """English paragraph with 3+ Hebrew words and no translation is flagged."""
        text = 'The verse reads בְּרֵאשִׁית בָּרָא אֱלֹהִים which begins the book.'
        blocks = [self._para(text)]
        results = find_untranslated(blocks)
        assert len(results) == 1
        _, runs = results[0]
        assert len(runs) >= 1

    def test_not_flagged_when_translated(self):
        """Hebrew followed by 'meaning: ...' is NOT flagged."""
        text = ('The concept of בְּרֵאשִׁית, meaning: "In the beginning", '
                'opens the Torah.')
        blocks = [self._para(text)]
        results = find_untranslated(blocks)
        assert len(results) == 0

    def test_not_flagged_with_lit(self):
        """Hebrew followed by 'lit.' gloss is NOT flagged."""
        text = 'The word בְּרֵאשִׁית (lit. "in the beginning of") starts Genesis.'
        blocks = [self._para(text)]
        results = find_untranslated(blocks)
        assert len(results) == 0

    def test_fully_hebrew_block_skipped(self):
        """A Hebrew-dominant block is not checked for 'untranslated' Hebrew."""
        text = 'בְּרֵאשִׁית בָּרָא אֱלֹהִים אֵת הַשָּׁמַיִם וְאֵת הָאָרֶץ'
        blocks = [self._para(text, is_hebrew=True)]
        results = find_untranslated(blocks)
        assert len(results) == 0

    def test_two_hebrew_words_not_flagged(self):
        """Only 2 Hebrew words → below 3-word threshold, not flagged."""
        text = 'The word תּוֹרָה שֶׁבְּעַל appears in this context.'
        blocks = [self._para(text)]
        results = find_untranslated(blocks)
        # 2 words only, shouldn't trigger
        assert len(results) == 0

    def test_parenthetical_source_not_flagged(self):
        """Hebrew inside parentheses as source reference is not flagged."""
        text = 'This is discussed in the Talmud (סנהדרין עד א).'
        blocks = [self._para(text)]
        results = find_untranslated(blocks)
        # Inside parens → treated as source citation
        assert len(results) == 0

    def test_footnote_block_skipped(self):
        """Footnote blocks are not checked."""
        text = '[1] בְּרֵאשִׁית בָּרָא אֱלֹהִים untranslated passage here.'
        blocks = [ContentBlock(
            type=BlockType.FOOTNOTE, text=text, html=text
        )]
        results = find_untranslated(blocks)
        assert len(results) == 0


# ---------------------------------------------------------------------------
# apply_translations
# ---------------------------------------------------------------------------

class TestApplyTranslations:
    def test_inserts_translation_gloss(self):
        """Matching Hebrew in a block gets a translation span inserted."""
        hebrew_run = 'בְּרֵאשִׁית'
        block = ContentBlock(
            type=BlockType.PARAGRAPH,
            text=f'The word {hebrew_run} begins the Torah.',
            html=f'The word {hebrew_run} begins the Torah.',
        )
        translations = {hebrew_run: 'In the beginning'}
        result = apply_translations([block], translations)
        assert 'In the beginning' in result[0].html
        assert 'translation' in result[0].html  # has the span class

    def test_no_translation_unchanged(self):
        """Block without Hebrew matching translations is unchanged."""
        block = ContentBlock(
            type=BlockType.PARAGRAPH,
            text='Pure English text here.',
            html='Pure English text here.',
        )
        result = apply_translations([block], {'שלום': 'peace'})
        assert result[0].html == 'Pure English text here.'


# ---------------------------------------------------------------------------
# wrap_hebrew_spans
# ---------------------------------------------------------------------------

class TestWrapHebrewSpans:
    def test_hebrew_run_wrapped(self):
        """Hebrew text gets wrapped in a dir=rtl span."""
        text = 'The verse בְּרֵאשִׁית starts here.'
        result = wrap_hebrew_spans(text)
        assert 'dir="rtl"' in result
        assert 'lang="he"' in result
        assert 'בְּרֵאשִׁית' in result

    def test_english_only_unchanged(self):
        """Pure English is returned unchanged."""
        text = 'This is pure English.'
        result = wrap_hebrew_spans(text)
        assert result == text
        assert 'dir="rtl"' not in result

    def test_english_preserved_outside_spans(self):
        """English text outside Hebrew runs is not wrapped."""
        text = 'Before בְּרֵאשִׁית after.'
        result = wrap_hebrew_spans(text)
        assert result.startswith('Before ')
        assert 'after.' in result

    def test_hebrew_with_inline_tags(self):
        """Hebrew inside <em> tags doesn't break HTML structure."""
        text = 'The word <em>בְּרֵאשִׁית</em> begins Genesis.'
        result = wrap_hebrew_spans(text)
        # <em> tag must survive intact (not escaped)
        assert '<em>' in result
        assert '</em>' in result
        # Should have RTL span wrapping
        assert 'dir="rtl"' in result

    def test_pure_hebrew_wrapped(self):
        """Pure Hebrew string produces at least one RTL span."""
        text = 'בְּרֵאשִׁית בָּרָא אֱלֹהִים'
        result = wrap_hebrew_spans(text)
        assert 'dir="rtl"' in result
        assert 'בְּרֵאשִׁית' in result


# ---------------------------------------------------------------------------
# translate_hebrew_runs — mock tests for error paths and JSON parsing
# ---------------------------------------------------------------------------

class TestTranslateHebrewRuns:
    def test_no_api_key_returns_empty(self):
        """No ANTHROPIC_API_KEY → returns empty dict silently."""
        result = translate_hebrew_runs(['בְּרֵאשִׁית'], api_key='')
        assert result == {}

    def test_successful_translation(self):
        """Successful API call returns parsed translations."""
        mock_response = MagicMock()
        mock_response.content = [MagicMock(text='{"בְּרֵאשִׁית": "In the beginning"}')]

        with patch('anthropic.Anthropic') as mock_anthropic_cls:
            mock_client = MagicMock()
            mock_client.messages.create.return_value = mock_response
            mock_anthropic_cls.return_value = mock_client

            result = translate_hebrew_runs(['בְּרֵאשִׁית'], api_key='test-key')

        assert result == {'בְּרֵאשִׁית': 'In the beginning'}

    def test_json_in_markdown_fence_parsed(self):
        """JSON wrapped in a markdown code fence is extracted correctly."""
        mock_response = MagicMock()
        mock_response.content = [MagicMock(
            text='Sure, here it is:\n```json\n{"שלום": "peace"}\n```'
        )]

        with patch('anthropic.Anthropic') as mock_anthropic_cls:
            mock_client = MagicMock()
            mock_client.messages.create.return_value = mock_response
            mock_anthropic_cls.return_value = mock_client

            result = translate_hebrew_runs(['שלום'], api_key='test-key')

        assert result == {'שלום': 'peace'}

    def test_malformed_json_returns_empty(self, capsys):
        """Malformed JSON response returns {} and prints a warning."""
        mock_response = MagicMock()
        mock_response.content = [MagicMock(text='not valid json at all')]

        with patch('anthropic.Anthropic') as mock_anthropic_cls:
            mock_client = MagicMock()
            mock_client.messages.create.return_value = mock_response
            mock_anthropic_cls.return_value = mock_client

            result = translate_hebrew_runs(['שלום'], api_key='test-key')

        assert result == {}

    def test_api_exception_returns_empty_with_warning(self, capsys):
        """API exception returns {} and prints a warning."""
        with patch('anthropic.Anthropic') as mock_anthropic_cls:
            mock_client = MagicMock()
            mock_client.messages.create.side_effect = RuntimeError('network error')
            mock_anthropic_cls.return_value = mock_client

            result = translate_hebrew_runs(['שלום'], api_key='test-key')

        assert result == {}
        captured = capsys.readouterr()
        assert 'Warning' in captured.out
