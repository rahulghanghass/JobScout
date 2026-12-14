"""Excel overview of all 100 pilot employers: configured status, what was really read, and the evidence behind it."""
import json, os, sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
import xlsxwriter
from history import STATUS, cfg, clock, db, places
from rules import CLASSES, FIELDS, eastern

READ = {'board': 'Whole board read', 'partial': 'Partial list read', 'detail': 'Known page read'}


def collected():
    """Per employer: last successful run, job counts and the latest failure. Empty without a database."""
    last, jobs, failed = {}, defaultdict(Counter), {}
    if not os.getenv('SCOUT_DB'):
        return last, jobs, failed
    d = db()
    for r in d.execute('select i,observed,scope,count from runs order by observed'):
        last[r['i']] = dict(r)
    stated = dict(d.execute('select i,declared_total from board_scans order by observed').fetchall())
    for i in last:
        last[i]['stated'] = stated.get(i)
    for r in d.execute("select i,geo,dates,date_class,description<>'' body,entity,review,us from jobs where status in ('listed','detail only')"):
        c = jobs[r['i']]
        c['stored'] += 1
        c[r['geo']] += 1
        c['body'] += r['body']
        c['released'] += bool(r['us'] and not r['review'])
        for field in json.loads(r['dates'] or '{}'):
            c['field', field] += 1
        if r['entity']:
            c['entity', r['entity']] += 1
        if r['date_class']:
            c['class', r['date_class']] += 1
    d.close()
    queue = os.getenv('SCOUT_QUEUE')
    if queue and Path(queue).exists():
        with closing(sqlite3.connect(queue, timeout=30)) as q:
            if q.execute("select 1 from sqlite_master where name='failures'").fetchone():
                failed = {i: (at, error) for i, at, error in q.execute('select i,at,error from failures order by at')}
    return last, jobs, failed


def names(counts, kind):
    found = sorted(((n, k[1]) for k, n in counts.items() if isinstance(k, tuple) and k[0] == kind), key=lambda x: -x[0])
    return '\n'.join(f'{k} ({n})' for n, k in found[:6]) + (f'\nand {len(found) - 6} more' if len(found) > 6 else '')


def main(path):
    last, jobs, failed = collected()
    w = xlsxwriter.Workbook(path, dict(strings_to_urls=False, strings_to_formulas=False))
    base = dict(font_name='Calibri', font_size=11, valign='top', text_wrap=True)
    title = w.add_format(dict(base, bg_color='#143049', font_color='white', bold=True, valign='vcenter'))
    head = w.add_format(dict(base, bg_color='#00766C', font_color='white', bold=True))
    note = w.add_format(dict(base, bg_color='#D9EFEC', font_color='#164943'))
    body, link = w.add_format(base), w.add_format(dict(base, font_color='#0060A5', underline=True))

    def sheet(name, caption, hint, columns, rows):
        s = w.add_worksheet(name)
        s.hide_gridlines(2)
        s.merge_range(0, 0, 0, len(columns) - 1, caption, title)
        s.merge_range(1, 0, 1, len(columns) - 1, hint, note)
        s.set_row(0, 28), s.set_row(1, 34)
        s.freeze_panes(4, 2)
        for n, (label, width) in enumerate(columns):
            s.set_column(n, n, width)
            s.write(3, n, label, head)
        for r, row in enumerate(rows, 4):
            for n, x in enumerate(row):
                if isinstance(x, str) and x.startswith('https://') and '\n' not in x:
                    s.write_url(r, n, x, link, 'Open link')
                else:
                    s.write(r, n, x, body)
        s.autofilter(3, 0, len(rows) + 3, len(columns) - 1)
        s.set_landscape(), s.fit_to_pages(1, 0), s.repeat_rows(3)

    rows, result = [], {}
    for i, c in cfg.items():
        run, n, bad = last.get(i), jobs[i], failed.get(i)
        if run and not (bad and clock(bad[0]) > clock(run['observed'])):
            bad = None
        result[i] = READ[run['scope']] if run else 'Refused or failed' if bad else 'Not attempted'
        at = run and eastern(clock(run['observed'])).strftime('%Y-%m-%d %H:%M %Z')
        rows.append([i, c['name'], c['cohort'], c['platform'] or 'None found', c['status'], result[i], run and run.get('stated'),
            *((n[k] for k in ('stored', 'US', 'US + international', 'International', 'Unknown', 'body', 'released')) if run else [None] * 7),
            names(n, 'field'), c['review'], c.get('affiliation', {}).get('parent', ''), c['note'], at or '', bad[1] if bad else '',
            c['board'] or c['feed'] or c['sample']])
    total = Counter(c['status'] for c in cfg.values())
    done = Counter((cfg[i]['status'], r) for i, r in result.items())
    kinds = [*READ.values(), 'Refused or failed', 'Not attempted']
    sheet('Summary', 'JobScout employer coverage, 100 pilot employers', 'Status is what the portal permits. The other columns show what the collector really did in the database this file was made from.',
        [('Status', 34), ('Employers', 12), *((k, 20) for k in kinds)], [[s, total[s], *(done[s, k] for k in kinds)] for s in STATUS]
        + [['All employers', len(cfg), *(sum(done[s, k] for s in STATUS) for k in kinds)]])
    sheet('Employers', 'Retrieval status of every employer', 'Empty counts mean that nothing was read, not that the employer has no jobs. Released jobs are US jobs of a confirmed employer.',
        [('ID', 6), ('H-1B employer', 38), ('Research class', 24), ('Platform', 22), ('Status', 26), ('Last result', 20), ('Jobs stated', 10), ('Jobs stored', 10), ('US', 9),
         ('US + abroad', 9), ('Abroad', 9), ('Location unknown', 11), ('Descriptions', 12), ('Released', 10), ('Date fields seen', 38), ('Held because', 32), ('Parent organization', 32),
         ('Notes', 60), ('Last successful read', 22), ('Failure since then', 60), ('Portal', 12)], rows)
    held = [i for i, c in cfg.items() if c.get('affiliation') or c.get('entities') or c['review']]
    sheet('Affiliations', 'Who hires, who files and who runs the portal', 'H-1B history belongs to the legal employer named in the filing. It is never passed on to a parent, sister or subsidiary.',
        [('ID', 6), ('Original H-1B employer', 38), ('Parent organization', 36), ('Portal operator', 34), ('Relation', 60), ('Hiring entities that release a job', 60), ('Hiring entities seen on postings', 46), ('Still held because', 34), ('Evidence', 70)],
        [[i, cfg[i]['name'], a.get('parent', 'Not settled'), a.get('portal', ''), a.get('relation', ''), '\n'.join(f'{k}: {v}' for k, v in cfg[i].get('entities', {}).items()) or 'None. Every job stays held.',
          names(jobs[i], 'entity'), cfg[i]['review'], '\n'.join(a.get('evidence', []))] for i in held for a in [cfg[i].get('affiliation', {})]])
    seen = Counter()
    for n in jobs.values():
        for k, v in n.items():
            if isinstance(k, tuple) and k[0] in ('field', 'class'):
                seen[k] += v
    sheet('Date evidence', 'What each source date is taken to mean', 'Only an original publication field with a clock time gives class 1. Refresh dates are stored but prove nothing.',
        [('Source field', 40), ('Meaning', 40), ('Jobs with this field', 20)], [[f, m, seen['field', f]] for f, m in FIELDS.items()])
    sheet('Date classes', 'Stored jobs per evidence class', 'Recent Postings accepts classes 1, 2 and 3.', [('Class', 10), ('Meaning', 60), ('Jobs', 12)], [[k, v, seen['class', k]] for k, v in CLASSES.items()])
    sheet('Location mappings', 'Site names accepted as US locations', 'A name counts only for its own employer. A star stands for any text after it.',
        [('ID', 6), ('Employer', 38), ('Name in the portal', 30), ('Verified place', 60), ('Verified on', 14), ('Evidence', 14)],
        [[x['i'], cfg[x['i']]['name'], x['name'], x['place'], x['verified'], x['evidence']] for group in places.values() for x in group])
    w.close()


if __name__ == '__main__':
    main(os.getenv('SCOUT_COVERAGE', 'Employer_coverage.xlsx'))
