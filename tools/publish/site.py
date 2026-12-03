#!/usr/bin/env python3
"""site.py: the exporter's text outputs to a small static site, in two layers.

    python3 tools/publish/site.py [--project DIR] [--dest DIR]

Reads export.dest (run export.py first) and writes publish.site (default out/site):
  index.html            the short layer: intro.md (one screen that gets a reader started), then the contents
  <NN-slug>.html        the deep layer: one page a chapter, each linking back to the contents
  style.css, fonts/     the theme and its face, copied beside the pages, so the folder works anywhere
Every page is stamped with its Markdown and the theme as sources. The output is the same for the same input, so a
project may declare it as a freshness `rebuild` family as well. Needs python-markdown; without it: SKIPPED, exit 0.
"""
import glob
import html
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import kitconf  # noqa: E402
import publib  # noqa: E402
import stamplib  # noqa: E402

PAGE = '''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title><link rel="stylesheet" href="style.css"></head>
<body>
{nav}
{body}
</body></html>
'''


def title_of(md):
    m = re.search(r'^# (.+)$', md, re.M)
    return m.group(1).strip() if m else 'Untitled'


def main(argv):
    if '-h' in argv or '--help' in argv:
        print(__doc__); return 0
    kit = kitconf.load(argv)
    need = publib.missing('markdown')
    if need:
        return publib.skip('site', need)
    src = publib.export_dir(kit)
    dest = os.path.abspath(argv[argv.index('--dest') + 1]) if '--dest' in argv else kit.path(kit.get('publish.site', 'out/site'))
    chapters = sorted(glob.glob(os.path.join(src, 'chapters', '*.md')))
    if not chapters:
        print('site: no chapters in %s: run export.py first' % os.path.relpath(src, kit.root)); return 1
    theme = publib.theme_path(kit)
    os.makedirs(os.path.join(dest, 'fonts'), exist_ok=True)
    written = []

    def write(name, text, sources):
        p = os.path.join(dest, name)
        with open(p, 'w', encoding='utf-8') as f:
            f.write(text)
        stamplib.record(p, sources, by='site.py')
        written.append(p)

    css = publib.font_faces(kit, inline_urls=False).replace('url("', 'url("fonts/') + '\n' + open(theme, encoding='utf-8').read()
    write('style.css', css, [theme])
    f = publib.font(kit)
    for p in sorted(glob.glob(os.path.join(f['dir'], f['prefix'] + '-*.woff2'))):
        shutil.copyfile(p, os.path.join(dest, 'fonts', os.path.basename(p)))
    toc = []
    for i, p in enumerate(chapters):
        md = open(p, encoding='utf-8').read()
        name = os.path.basename(p)[:-3] + '.html'
        t = title_of(md)
        toc.append('<li><a href="%s">%s</a></li>' % (name, html.escape(t)))
        prev_link = '<a href="%s">Previous</a> · ' % (os.path.basename(chapters[i - 1])[:-3] + '.html') if i else ''
        next_link = ' · <a href="%s">Next</a>' % (os.path.basename(chapters[i + 1])[:-3] + '.html') if i + 1 < len(chapters) else ''
        nav = '<nav>%s<a href="index.html">Contents</a>%s</nav>' % (prev_link, next_link)
        write(name, PAGE.format(title=html.escape('%s: %s' % (kit.name, t)), nav=nav, body=publib.md_html(md)), [p, theme])
    intro = os.path.join(src, 'intro.md')
    lead = publib.md_html(open(intro, encoding='utf-8').read()) if os.path.exists(intro) else '<h1>%s</h1>' % html.escape(kit.name)
    body = lead + '\n<nav class="toc"><h2>The whole book</h2><p class="layer">Ready for more? Each part on its own page.</p><ol>\n%s\n</ol></nav>' % '\n'.join(toc)
    write('index.html', PAGE.format(title=html.escape(kit.name), nav='', body=body), ([intro] if os.path.exists(intro) else []) + chapters + [theme])
    for p in sorted(glob.glob(os.path.join(dest, '*.html'))):       # a page no chapter makes any more (a renamed chapter)
        if p not in written:
            os.remove(p)
            stamplib.forget(p)
    print('site: %d pages into %s' % (len(written) - 1, os.path.relpath(dest, kit.root) if dest.startswith(kit.root) else dest))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
