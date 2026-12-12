#!/usr/bin/env python3
"""publib.py: what pdf.py and site.py share: Markdown to HTML, the theme, the face, and the optional-dependency check.

The publishing kit is optional. It needs python-markdown (both), and for the PDF also Playwright with Chromium,
pypdf and, for hyphenation, pyphen (requirements-publish.txt). Without them each tool says SKIPPED, names what is missing and
exits 0: the core kit (export, checks, freshness, release) never depends on it.
"""
import importlib.util
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import kitconf  # noqa: E402
from lintlib import sub_comments  # noqa: E402

DEFAULT_FONT = {'family': 'Kit Serif', 'dir': os.path.join(HERE, 'fonts', 'eb-garamond'), 'prefix': 'eb-garamond-latin',
                'embedded': 'Garamond'}   # a word of the face's own name, as the PDF's font list shows it


def missing(*mods):
    return [m for m in mods if importlib.util.find_spec(m) is None]


def skip(tool, mods):
    print('%s: SKIPPED, needs %s (pip install -r requirements-publish.txt%s). Nothing was built or stamped.'
          % (tool, ', '.join(mods), '; python3 -m playwright install chromium' if 'playwright' in mods else ''))
    return 0


def theme_path(kit):
    t = kit.get('publish.theme')
    return kit.path(t) if t else os.path.join(HERE, 'theme.css')


def font(kit):
    f = dict(DEFAULT_FONT)
    f.update(kit.get('publish.font', {}) or {})
    if f['dir'] != DEFAULT_FONT['dir']:
        f['dir'] = kit.path(f['dir'])
    return f


def font_faces(kit, inline_urls=True):
    """@font-face rules for the face's four files (<prefix>-400-normal.woff2 ...), as file:// URLs."""
    f, rules = font(kit), []
    for weight in ('400', '700'):
        for style in ('normal', 'italic'):
            p = os.path.join(f['dir'], '%s-%s-%s.woff2' % (f['prefix'], weight, style))
            if os.path.exists(p):
                url = 'file://' + p if inline_urls else os.path.basename(p)
                rules.append('@font-face{font-family:"%s";font-weight:%s;font-style:%s;font-display:block;src:url("%s") format("woff2")}'
                             % (f['family'], weight, style, url))
    return '\n'.join(rules)


def md_html(text):
    import markdown
    text = sub_comments(text, lambda c: '')
    return markdown.markdown(text, extensions=['tables', 'fenced_code', 'smarty', 'toc'])


def export_dir(kit):
    return kit.path(kit.get('export.dest', 'out/export'))
