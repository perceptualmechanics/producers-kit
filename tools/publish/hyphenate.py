"""Soft hyphens for justified two-column text.

Chromium in the build container has no English hyphenation dictionary, so `hyphens:auto`
does nothing and a justified line with a long word in it spreads its spaces wide. This
inserts soft hyphens (U+00AD) into long words in running text, using the `pyphen` library
(pip install pyphen). The browser breaks at one only when a line needs it; otherwise it's
invisible, and copying text out of the PDF gives the plain word.

Only justified running text inside <p> and <li> is touched: never headings, tables, left-aligned entry lists, tags, or attribute values.
If pyphen isn't installed, the HTML comes back unchanged and the builder notes it once.
Lifted unchanged from the project this kit came from.
"""
import re

try:
    import pyphen
    _DIC = pyphen.Pyphen(lang='en_US', left=3, right=3)
except ImportError:
    _DIC = None

SHY = '­'
_WORD = re.compile(r'[A-Za-z]{7,}')
_SKIP = ('entry', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'th', 'td', 'style', 'script', 'title', 'code')


def available():
    return _DIC is not None


def _word(m):
    w = m.group(0)
    if w.isupper():
        return w
    return _DIC.inserted(w, hyphen=SHY)


def hyphenate_html(html):
    if _DIC is None:
        return html
    out, stack = [], []
    for part in re.split(r'(<[^>]+>)', html):
        if part.startswith('<'):
            m = re.match(r'<(/?)([a-zA-Z0-9]+)', part)
            if m and not part.endswith('/>'):
                tag = m.group(2).lower()
                if m.group(1):
                    base = lambda t: 'ul' if t == 'entry' else t
                    if any(base(t) == tag for t in stack):
                        while stack and base(stack.pop()) != tag:
                            pass
                elif tag not in ('br', 'img', 'hr', 'meta', 'link', 'input'):
                    # left-aligned entry lists (class="entry") don't need it
                    stack.append('entry' if re.search(r'class="[^"]*entry', part) and tag == 'ul' else tag)
            out.append(part)
        elif any(t in ('p', 'li') for t in stack) and not any(t in _SKIP for t in stack):
            out.append(_WORD.sub(_word, part))
        else:
            out.append(part)
    return ''.join(out)


# After layout, keep only the soft hyphens a line actually broke at. The rest are removed
# before printing, so the PDF's text layer holds plain words (searchable, clean to copy)
# except where a word really is split across two lines. Removing an unused soft hyphen
# can't change the layout: it was invisible and zero-width.
_STRIP_JS = r"""(width) => {
  const b = document.body, old = b.style.width; b.style.width = width;
  const SHY = '­', w = document.createTreeWalker(b, NodeFilter.SHOW_TEXT), nodes = [];
  while (w.nextNode()) if (w.currentNode.nodeValue.includes(SHY)) nodes.push(w.currentNode);
  const r = document.createRange(), plan = []; let kept = 0, removed = 0;
  for (const n of nodes) {
    const v = n.nodeValue, keep = new Set();
    for (let i = 1; i < v.length - 1; i++) {
      if (v[i] !== SHY) continue;
      r.setStart(n, i - 1); r.setEnd(n, i); const a = r.getBoundingClientRect();
      r.setStart(n, i + 1); r.setEnd(n, i + 2); const cr = r.getClientRects(); const c = cr.length ? cr[cr.length - 1] : r.getBoundingClientRect();
      if (Math.abs(c.top - a.top) > 2) keep.add(i);
    }
    plan.push([n, v, keep]);
  }
  for (const [n, v, keep] of plan) {
    let s = '';
    for (let i = 0; i < v.length; i++) {
      if (v[i] !== SHY) s += v[i]; else if (keep.has(i)) { s += v[i]; kept++; } else removed++;
    }
    n.nodeValue = s;
  }
  b.style.width = old; return [kept, removed];
}"""


def strip_unused(page, width='7.1in'):
    """Call on a Playwright page after loading and before page.pdf(). `width` is the
    printed text block (Letter 8.5in minus the left and right @page margins)."""
    if _DIC is None:
        return None
    page.emulate_media(media='print')
    return page.evaluate(_STRIP_JS, width)
