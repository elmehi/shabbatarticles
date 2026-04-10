"""Shared fixtures for the test suite."""

import pytest
from bs4 import BeautifulSoup


# ---------------------------------------------------------------------------
# HTML helpers
# ---------------------------------------------------------------------------

def make_soup(body_html: str) -> BeautifulSoup:
    """Wrap body HTML in a minimal page and parse it."""
    html = f'<html><body>{body_html}</body></html>'
    return BeautifulSoup(html, 'html.parser')


def make_article_html(content_html: str, title: str = 'Test Article',
                       author: str = 'Test Author') -> bytes:
    """Full article HTML as bytes (so encoding detection works)."""
    html = f"""<!DOCTYPE html>
<html>
<head><meta charset="utf-8"><title>{title}</title></head>
<body>
  <h1>{title}</h1>
  <div class="field--name-field-authors"><a>{author}</a></div>
  <div class="text-formatted">
    {content_html}
  </div>
</body>
</html>"""
    return html.encode('utf-8')


# ---------------------------------------------------------------------------
# Sample Hebrew text
# ---------------------------------------------------------------------------

HEBREW_SENTENCE = 'בְּרֵאשִׁית בָּרָא אֱלֹהִים אֵת הַשָּׁמַיִם וְאֵת הָאָרֶץ'
HEBREW_SHORT = 'תּוֹרָה'
ENGLISH_SENTENCE = 'The Torah portion this week deals with the creation narrative.'
MIXED_SENTENCE = f'The verse reads: {HEBREW_SENTENCE} which begins the Torah.'


@pytest.fixture
def hebrew_sentence():
    return HEBREW_SENTENCE


@pytest.fixture
def mixed_sentence():
    return MIXED_SENTENCE
