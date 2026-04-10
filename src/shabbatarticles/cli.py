"""
cli.py — Command-line interface.

Usage (same interface as the old article_to_pdf.py):
    python -m shabbatarticles [--compact|--aesthetic] output.pdf URL1 URL2 ...
    cat article.md | python -m shabbatarticles output.pdf
"""

from __future__ import annotations

import argparse
import signal
import sys
from pathlib import Path

import html as _html_module

from .extract import extract_article
from .fetch import FetchError, fetch_many
from .hebrew import apply_translations, find_untranslated, tag_blocks, translate_hebrew_runs
from .pdf import generate_pdf
from .render import render_document


def _timeout_handler(signum, frame):
    print('\nTimed out.', file=sys.stderr)
    sys.exit(1)


def _process_url(url: str, html_bytes: bytes) -> tuple[str, str, list]:
    """Extract and tag blocks from a fetched article."""
    title, author, blocks = extract_article(html_bytes)
    blocks = tag_blocks(blocks)

    # Auto-translate untranslated Hebrew runs if API key is available
    untranslated = find_untranslated(blocks)
    if untranslated:
        all_runs = [run for _, runs in untranslated for run in runs]
        context = ' '.join(b.text for b, _ in untranslated[:3])
        translations = translate_hebrew_runs(all_runs, context=context)
        if translations:
            blocks = apply_translations(blocks, translations)
            print(f'  Translated {len(translations)} Hebrew passage(s)', flush=True)

    return title, author, blocks


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog='shabbatarticles',
        description='Compile Torah articles into a print-ready PDF.',
    )
    parser.add_argument('output', help='Output PDF path')
    parser.add_argument('urls', nargs='*', help='Article URLs to fetch')
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        '--aesthetic', dest='mode', action='store_const', const='aesthetic',
        help='Aesthetic (book-like) layout — default',
    )
    mode_group.add_argument(
        '--compact', dest='mode', action='store_const', const='compact',
        help='Compact layout — more text per page',
    )
    parser.set_defaults(mode='aesthetic')
    args = parser.parse_args(argv)

    # 120s global timeout (Unix only)
    if hasattr(signal, 'SIGALRM'):
        signal.signal(signal.SIGALRM, _timeout_handler)
        signal.alarm(120)

    urls = [u for u in args.urls if u.startswith('http')]

    if urls:
        print(f'Fetching {len(urls)} article(s)...', flush=True)
        fetch_results = fetch_many(urls)

        articles = []
        for idx, url, result, error in fetch_results:
            if error or result is None:
                print(f'  Skipping {url}: {error}', flush=True)
                continue
            try:
                title, author, blocks = _process_url(url, result.html_bytes)
                articles.append((title, author, blocks))
                print(
                    f'  [{len(articles)}/{len(urls)}] "{title}" by {author or "unknown"}',
                    flush=True,
                )
            except Exception as exc:
                import os as _os
                print(f'  Error processing {url}: {exc}', flush=True)
                if _os.environ.get('SHABBAT_DEBUG'):
                    import traceback
                    traceback.print_exc()

        failed = len(urls) - len(articles)
        if not articles:
            print('No articles could be processed.', file=sys.stderr)
            sys.exit(1)
        if failed:
            print(f'  {len(articles)} of {len(urls)} articles succeeded '
                  f'({failed} failed)', flush=True)

    else:
        # stdin mode — expect raw text (backward compatibility)
        md = sys.stdin.read()
        if not md.strip():
            print('Error: no URLs given and no input on stdin.', file=sys.stderr)
            sys.exit(1)
        # Split on blank lines to produce one ContentBlock per paragraph
        from .extract import BlockType, ContentBlock
        import re as _re
        blocks = [
            ContentBlock(
                type=BlockType.PARAGRAPH,
                text=para,
                html=_html_module.escape(para),
            )
            for para in _re.split(r'\n\s*\n', md)
            if para.strip()
        ]
        if not blocks:
            blocks = [ContentBlock(
                type=BlockType.PARAGRAPH,
                text=md.strip(),
                html=_html_module.escape(md.strip()),
            )]
        articles = [('Article', '', blocks)]

    html = render_document(articles, mode=args.mode)
    generate_pdf(html, args.output)
    if hasattr(signal, 'SIGALRM'):
        signal.alarm(0)


if __name__ == '__main__':
    main()
