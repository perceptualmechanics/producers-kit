#!/usr/bin/env python3
"""pdf.py: the exporter's reader edition to a themed, hyphenated, two-column Letter PDF.

    python3 tools/publish/pdf.py [--project DIR] [--out FILE]

Reads export.dest/book.md (run export.py first) and writes publish.pdf (default out/<project name>.pdf), stamped
with book.md and the theme as its sources. The face is the theme's (tools/publish/fonts, or kit.toml [publish] font).

Two guards, lifted from the project this kit came from, where each failure once shipped unseen:
  - every word of the text is in the PDF (a face that had not loaded printed invisible text, with every check clean);
  - the face is embedded (a missing face falls back to a system serif without a word of warning).
Needs python-markdown, Playwright with Chromium, pypdf; pyphen for hyphenation. Without them: SKIPPED, exit 0.
"""
import html as _html
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import kitconf  # noqa: E402
import publib  # noqa: E402
import stamplib  # noqa: E402

# homemade: the share of the text's words the printed PDF must give back. A face that failed to load prints next to
# nothing; a good print gives back a little more than the text, its running heads and page numbers (2231 of 2198,
# 1.015, for the sample book).
PRINTED = 0.9
# Chromium writes the time of printing into every PDF, and nothing else differs between two prints of the same page
DATES = re.compile(rb"/(?:CreationDate|ModDate) \(D:[^)]*\)")


def same_print(new, old):
    """Is `new` the print `old` already is, but for when it was printed?"""
    try:
        with open(new, 'rb') as a, open(old, 'rb') as b:
            return DATES.sub(b'', a.read()) == DATES.sub(b'', b.read())
    except OSError:
        return False


def main(argv):
    if '-h' in argv or '--help' in argv:
        print(__doc__); return 0
    kit = kitconf.load(argv)
    need = publib.missing('markdown', 'playwright', 'pypdf')
    if need:
        return publib.skip('pdf', need)
    import hyphenate
    from playwright.sync_api import sync_playwright
    from pypdf import PdfReader
    src = os.path.join(publib.export_dir(kit), 'book.md')
    if not os.path.exists(src):
        print('pdf: %s is not built: run export.py first' % os.path.relpath(src, kit.root)); return 1
    out = argv[argv.index('--out') + 1] if '--out' in argv else kit.path(kit.get('publish.pdf', 'out/%s.pdf' % kit.name))
    theme = publib.theme_path(kit)
    body = publib.md_html(open(src, encoding='utf-8').read())
    if not hyphenate.available():
        print('pdf: note: pip install pyphen for hyphenated text; building without it')
    body = hyphenate.hyphenate_html(body)
    css = open(theme, encoding='utf-8').read()
    page = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><title>%s</title><style>%s\n%s</style></head>'
            '<body><div class="cols">%s</div></body></html>') % (_html.escape(kit.name), publib.font_faces(kit), css, body)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    tmp_html = out + '.html'
    open(tmp_html, 'w', encoding='utf-8').write(page)
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            pg = b.new_page()
            pg.goto('file://' + os.path.abspath(tmp_html))
            pg.evaluate('document.fonts.ready')
            hyphenate.strip_unused(pg, width='7.1in')
            pg.pdf(path=out + '.part', format='Letter', print_background=True, prefer_css_page_size=True)
            b.close()
    finally:
        os.remove(tmp_html)
    words_src = len(re.sub(r'<[^>]+>', ' ', _html.unescape(body)).replace('­', '').split())
    reader = PdfReader(out + '.part')
    words_pdf = sum(len((p.extract_text() or '').split()) for p in reader.pages)
    if words_src and words_pdf < PRINTED * words_src:
        os.remove(out + '.part')
        print('pdf: the PDF holds %d words of the text\'s %d: text failed to print (a face not loaded?)' % (words_pdf, words_src)); return 1
    fam = publib.font(kit)['embedded']                 # the name the face's files carry inside the PDF
    faces = set()
    for p in reader.pages:
        for f in ((p.get('/Resources') or {}).get('/Font') or {}).values():
            faces.add(str(f.get_object().get('/BaseFont', '')))
    if not any(fam.lower() in x.lower() for x in faces):
        os.remove(out + '.part')
        print('pdf: the PDF does not embed the theme\'s face %r (it has %s): the face fell back' % (fam, sorted(faces))); return 1
    if same_print(out + '.part', out):
        os.remove(out + '.part')                       # an unchanged book keeps its file, and its stamp
    else:
        os.replace(out + '.part', out)
    stamplib.record(out, [src, theme], by='pdf.py')
    print('pdf: %s, %d pages, %d words' % (os.path.relpath(out, kit.root), len(reader.pages), words_pdf))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
