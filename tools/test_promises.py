#!/usr/bin/env python3
"""test_promises.py: the tools' promises that a planted error can't show (each is a thing done right, not a mistake
caught), in a temp folder.

    python3 tools/test_promises.py

1. apply.py applies tracks in number order: T2's edit lands before T10's, which edits the text T2 wrote. (In name
   order T10 comes first and finds nothing to change.)
2. apply.py keeps edits inside the project: one aimed at ../outside.md is a conflict, and nothing is written.
3. export.py splits chapters only at headings a reader sees: a heading inside a comment starts no chapter.
4. export.py takes comments out and leaves code alone: one shown in a code block or a code span is text.
5. export.py leaves out a section writing.not_printed names, and the outline still gives lines in the master.
6. stalelint reads "(see above)" as prose and "twenty-six" as 26, and flags a pointer to a section that isn't printed.
7. ledger/verify.py reads an entry added by hand with no status or count, and writes only when asked to.
8. qa.py --stamp records every clean check, however many finish at once.
Exit 0 when every promise holds; 1 otherwise.
"""
import json, os, shutil, subprocess, sys, tempfile

TOOLS = os.path.dirname(os.path.abspath(__file__))


def tool(name, *args):
    r = subprocess.run([sys.executable, os.path.join(TOOLS, name), *args], capture_output=True, text=True,
                       env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
    return r.returncode, (r.stdout + r.stderr).strip()


def apply(proj, edits): return tool('apply.py', edits, '--project', proj)


def main():
    tmp = tempfile.mkdtemp(prefix='kit-promises-')
    try:
        proj, edits = os.path.join(tmp, 'proj'), os.path.join(tmp, 'edits')
        os.makedirs(proj); os.makedirs(edits)
        open(os.path.join(proj, 'kit.toml'), 'w').write('[project]\nname = "Apply Test"\n')
        book = os.path.join(proj, 'book.md')
        open(book, 'w').write('one\n')
        for track, old, new in (('T2', 'one', 'two'), ('T10', 'two', 'ten')):
            json.dump([{'file': 'book.md', 'old': old, 'new': new}], open(os.path.join(edits, track + '.json'), 'w'))
        rc, out = apply(proj, edits)
        got = open(book).read()
        results = [('number order: T2, then T10', rc == 0 and got == 'ten\n', out)]

        outside = os.path.join(tmp, 'outside.md')
        open(outside, 'w').write('keep\n')
        shutil.rmtree(edits); os.makedirs(edits)
        json.dump([{'file': '../outside.md', 'old': 'keep', 'new': 'changed'}], open(os.path.join(edits, 'T1.json'), 'w'))
        rc, out = apply(proj, edits)
        results.append(('an edit outside the project is refused', rc == 1 and open(outside).read() == 'keep\n', out))

        open(os.path.join(proj, 'master.md'), 'w').write('# One\ntext\n<!--\n# Hidden\n-->\n# Two\nend\n')
        def export(): return tool('export.py', '--project', proj, '--dest', os.path.join(tmp, 'export'))
        rc, out = export()
        made = sorted(os.listdir(os.path.join(tmp, 'export', 'chapters'))) if rc == 0 else []
        results.append(('a heading in a comment starts no chapter', made == ['01-one.md', '02-two.md'], out + ' ' + repr(made)))

        code = '```\n<!-- shown -->\n```\n\nWrite `<!-- @intro -->` once.'
        open(os.path.join(proj, 'master.md'), 'w').write('# One\n' + code + '\n<!-- a note -->\n# Two\n<!-- @intro -->\nstart here\n')
        rc, out = export()
        book = open(os.path.join(tmp, 'export', 'book.md')).read() if rc == 0 else ''
        intro = open(os.path.join(tmp, 'export', 'intro.md')).read() if rc == 0 else ''
        results.append(('a comment shown in code stays, any other goes', code in book and 'a note' not in book and '# Two' in intro, book + intro))

        open(os.path.join(proj, 'kit.toml'), 'a').write('[writing]\nnot_printed = ["Notes"]\n')
        open(os.path.join(proj, 'master.md'), 'w').write('# One\ntext\n## Notes\nours alone\n### Deeper\nours too\n# Two\nend\n')
        rc, out = export()
        made = {n: open(os.path.join(tmp, 'export', n)).read() for n in ('book.md', 'outline.json')} if rc == 0 else {}
        results.append(('a section not printed is not exported', made and 'ours' not in made['book.md'] and 'Deeper' not in made['book.md']
                        and [(h['title'], h['line']) for h in json.loads(made['outline.json'])] == [('One', 1), ('Two', 7)], repr(made)))

        os.makedirs(os.path.join(proj, 'lists'))
        json.dump({'counts': [{'id': 'beds', 'what': 'beds', 'n': 26, 'phrases': [r'\b(NUM) beds']}]},
                  open(os.path.join(proj, 'lists', 'counts.json'), 'w'))
        open(os.path.join(proj, 'master.md'), 'w').write('# One\nTwenty-six beds (see above).\n(see Notes)\n# Notes\nours\n')
        rc, out = tool('stalelint.py', '--project', proj)
        results.append(('stalelint flags the pointer no reader can follow, and only that',
                        rc == 1 and "X1] no heading is called 'Notes'" in out and 'stalelint: 1 flag(s)' in out, out))

        os.makedirs(os.path.join(proj, 'ledger'))
        json.dump({'sources': {'master': 'master.md'}, 'entries': [
            {'id': 'new', 'category': 'facts', 'summary': 'added by hand', 'seen': ['review-1'], 'status_set_by': 'check',
             'checks': [{'file': 'master', 'expect': 'absent', 're': 'theirs'}]}]}, open(os.path.join(proj, 'ledger', 'ledger.json'), 'w'))
        open(os.path.join(proj, 'ledger', 'ledger.md'), 'w').close()
        ledger = os.path.join(proj, 'ledger', 'ledger.json')
        before = open(ledger).read()
        rc, out = tool(os.path.join('ledger', 'verify.py'), '--project', proj)
        results.append(('a ledger entry added by hand is read, and a check writes nothing',
                        rc == 1 and 'open -> fixed' in out and open(ledger).read() == before, out))
        rc, out = tool(os.path.join('ledger', 'verify.py'), '--write', '--project', proj)
        after, again = open(ledger).read(), tool(os.path.join('ledger', 'verify.py'), '--project', proj)
        results.append(('--write sets the status, and the next check is clean',
                        rc == 0 and json.loads(after)['entries'][0]['status'] == 'fixed' and again[0] == 0, out + again[1]))

        names = ['c%d' % i for i in range(8)]
        with open(os.path.join(proj, 'kit.toml'), 'a') as f:
            f.writelines('[[qa.checks]]\nname = "%s"\nrun = "true"\nstamp = ["master.md"]\n' % n for n in names)
        rc, out = tool('qa.py', '--stamp', '--project', proj)
        got = sorted(json.load(open(os.path.join(proj, 'stamps.json')))) if rc == 0 else []
        results.append(('every check stamped at once is recorded', got == ['check:' + n for n in names], out + repr(got)))

        for name, ok, out in results:
            print('  %s: %s' % (name, 'as promised' if ok else 'FAILED: ' + out[-300:]))
        bad = sum(not ok for _, ok, _ in results)
        print('test_promises: %d promises, %s' % (len(results), 'all kept' if not bad else '%d FAILED' % bad))
        return 1 if bad else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
