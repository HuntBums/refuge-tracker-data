#!/usr/bin/env python3
"""Hunt Bums refuge tracker: ingest CDFW Waterfowl Hunt Results.

Checks CDFW's waterfowl page, downloads new or revised hunt-result PDFs, archives
them, parses and validates every row, merges verified rows into the normalized
record set and writes the dataset the tracker page reads.

Exit codes: 0 ok (with or without new data), 1 a report failed validation
(last good data kept for that report), 2 the CDFW source could not be reached.

Standard library only. Needs the `pdftotext` command (poppler-utils).
"""
import argparse, base64, csv, datetime, hashlib, html, io, json, os, re, subprocess, sys, tempfile, time, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEMA = 2
MONTHS = {m: i + 1 for i, m in enumerate(['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'])}
FIELDS = ['season', 'area', 'region', 'date', 'hunters', 'ducks', 'geese', 'species1', 'species2', 'source_doc']


class SourceUnavailable(Exception):
    pass


class ReportInvalid(Exception):
    pass


# ---------------------------------------------------------------- fetching
class HttpFetcher:
    """Polite fetcher: identifies itself, waits between requests, retries with backoff."""

    def __init__(self, user_agent, pause=1.0, retries=3, timeout=60):
        self.ua, self.pause, self.retries, self.timeout, self._last = user_agent, pause, retries, timeout, 0

    def get(self, url):
        err = None
        for attempt in range(self.retries):
            wait = self.pause - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            try:
                req = urllib.request.Request(url, headers={'User-Agent': self.ua})
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    self._last = time.time()
                    return r.read()
            except Exception as e:  # network, HTTP or timeout
                err = e
                self._last = time.time()
                time.sleep(2 ** attempt * 3)
        raise SourceUnavailable('%s: %s' % (url, err))


# ---------------------------------------------------------------- discovery
def season_of(year, month):
    y = year if month >= 7 else year - 1
    return '%d-%02d' % (y, (y + 1) % 100)


def discover(page_html, min_season):
    """Return [{doc, url, kind, season, label}] for every hunt-results report linked on the page."""
    out, seen = [], set()
    for m in re.finditer(r'<a[^>]+href="([^"]*FileHandler\.ashx\?DocumentID=(\d+)[^"]*)"[^>]*>(.*?)</a>', page_html, re.S | re.I):
        url, doc = html.unescape(m.group(1)), m.group(2)
        label = html.unescape(re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', m.group(3)))).strip()
        if 'hunt results' not in label.lower() or doc in seen:
            continue
        a = re.match(r'^(\d{4})\s*[-/]\s*(\d{4})\s+Waterfowl Hunt Results', label, re.I)
        if a:
            season = '%s-%s' % (a.group(1), a.group(2)[2:])
            kind = 'season'
        else:
            w = re.match(r'^Waterfowl Hunt Results\s*[-:]\s*(.+)$', label, re.I)
            yr = re.search(r'(20\d\d)\s*$', label)
            mo = re.search(r'(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d', label, re.I)
            if not (w and yr and mo):
                continue
            # a week that spans New Year is labelled with its last year; use the last month named
            months = re.findall(r'(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*', label, re.I)
            season = season_of(int(yr.group(1)), MONTHS[months[-1].lower()[:3]])
            kind = 'week'
        if season < min_season:
            continue
        if url.startswith('//'):
            url = 'https:' + url
        seen.add(doc)
        out.append(dict(doc=doc, url=url, kind=kind, season=season, label=label))
    return out


# ---------------------------------------------------------------- parsing
ROW = re.compile(r'^(?P<name>.*?\S)\s+(?P<d>\d{1,2}/\d{1,2})(?:/\d{2,4})?(?:\s+(?P<rest>.*))?$')
CODE = re.compile(r'^[A-Z]{4}(?:/[A-Z]{4})*$')


def pdf_to_text(data):
    if not data.startswith(b'%PDF'):
        raise ReportInvalid('not a PDF (starts with %r)' % data[:20])
    with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as f:
        f.write(data)
        path = f.name
    try:
        r = subprocess.run(['pdftotext', '-layout', path, '-'], capture_output=True, timeout=120)
        if r.returncode != 0:
            raise ReportInvalid('pdftotext failed: %s' % r.stderr.decode('utf-8', 'ignore')[:200])
        return r.stdout.decode('utf-8', 'ignore')
    finally:
        os.unlink(path)


def norm_area(raw, cfg):
    key = re.sub(r'\s+', ' ', raw).strip().upper()
    if key in cfg['_alias']:
        return cfg['_alias'][key]
    return cfg['_canon'].get(key)


def parse_report(text, season, cfg):
    """Parse one report's text. Returns (rows, notes). Raises ReportInvalid if it is not a usable report."""
    if not re.search(r'Waterfowl\s+Hunt\s+Results', text, re.I):
        raise ReportInvalid('no "Waterfowl Hunt Results" heading found')
    y1 = int(season[:4])
    rows, notes, cand, unparsed, unknown = {}, [], 0, [], set()
    for ln in text.splitlines():
        m = ROW.match(ln.rstrip())
        if not m:
            continue
        mo, dy = map(int, m.group('d').split('/'))
        if not (1 <= mo <= 12 and 1 <= dy <= 31):
            continue
        cand += 1
        toks = (m.group('rest') or '').split()
        ints = []
        for t in toks:
            if re.fullmatch(r'[\d,]+', t):
                ints.append(int(t.replace(',', '')))
            else:
                break
        if not ints:
            # no counts printed (for example CLOSED): the area did not report. Not a zero.
            notes.append(('no_result', ln.strip()))
            continue
        if len(ints) < 4:
            if not any(ints):
                notes.append(('no_result', ln.strip()))  # blank columns after a closed season: nothing reported
            else:
                unparsed.append(ln.strip())
            continue
        h, d, g, w = ints[:4]
        area = norm_area(m.group('name'), cfg)
        if area is None:
            unknown.add(re.sub(r'\s+', ' ', m.group('name')).strip())
            continue
        try:
            date = datetime.date(y1 if mo >= 7 else y1 + 1, mo, dy)
        except ValueError:
            unparsed.append(ln.strip())
            continue
        sp = [t.split('/')[0] for t in toks[4:] if CODE.match(t)]
        for c in sp:
            if c not in cfg['species']:
                notes.append(('unknown_species_code', '%s on %s %s' % (c, area, date)))
        if d + g != w:
            notes.append(('total_mismatch', '%s %s: %d ducks + %d geese, printed total %d' % (area, date, d, g, w)))
        if h and d / h > 7.5:
            notes.append(('above_limit_check', '%s %s: %d ducks from %d hunters' % (area, date, d, h)))
        rec = dict(season=season, area=area, region=cfg['_region'][area], date=date.isoformat(), hunters=h, ducks=d, geese=g,
                   species1=sp[0] if sp else '', species2=sp[1] if len(sp) > 1 else '')
        key = (area, rec['date'])
        if key in rows:
            if all(rows[key][k] == rec[k] for k in ('hunters', 'ducks', 'geese')):
                notes.append(('duplicate_dropped', '%s %s' % key))
            else:
                notes.append(('conflicting_duplicate_kept_first', '%s %s: kept %s/%s/%s, ignored %s/%s/%s' % (
                    area, rec['date'], rows[key]['hunters'], rows[key]['ducks'], rows[key]['geese'], h, d, g)))
            continue
        rows[key] = rec
    if unknown:
        raise ReportInvalid('unrecognized area name(s): %s. Add them to config.json before these rows can publish.' % ', '.join(sorted(unknown)))
    if not rows:
        raise ReportInvalid('no result rows found')
    if len(unparsed) > max(2, 0.05 * cand):
        raise ReportInvalid('%d of %d rows could not be read, for example: %s' % (len(unparsed), cand, unparsed[0]))
    for u in unparsed:
        notes.append(('row_skipped_unreadable', u))
    return list(rows.values()), notes


# ---------------------------------------------------------------- storage
def load_cfg(path=None):
    cfg = json.load(open(path or os.path.join(HERE, 'config.json')))
    cfg['_alias'] = {k.upper(): v for k, v in cfg['aliases'].items()}
    cfg['_canon'], cfg['_region'] = {}, {}
    for rk, r in cfg['regions'].items():
        for a in r['areas']:
            cfg['_canon'][a.upper()] = a
            cfg['_region'][a] = rk
    return cfg


def atomic_write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'wb') as f:
        f.write(data if isinstance(data, bytes) else data.encode('utf-8'))
    os.replace(tmp, path)


def load_records(data_dir):
    p = os.path.join(data_dir, 'records.csv')
    recs = {}
    if os.path.exists(p):
        with open(p, newline='', encoding='utf-8') as f:
            for r in csv.DictReader(f):
                for k in ('hunters', 'ducks', 'geese'):
                    r[k] = int(r[k])
                recs[(r['season'], r['area'], r['date'])] = r
    return recs


def records_csv(recs):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=FIELDS, lineterminator='\n')
    w.writeheader()
    for k in sorted(recs, key=lambda k: (k[2], k[1])):
        w.writerow({f: recs[k][f] for f in FIELDS})
    return buf.getvalue()


def load_json(path, default):
    return json.load(open(path)) if os.path.exists(path) else default


# ---------------------------------------------------------------- dataset
def build_dataset(recs, state, cfg):
    seasons = sorted({k[0] for k in recs})
    areas, aidx, sp, spi = [], {}, [''], {'': 0}
    rows = {s: [] for s in seasons}
    for k in sorted(recs, key=lambda k: (k[2], k[1])):
        r = recs[k]
        if r['area'] not in aidx:
            aidx[r['area']] = len(areas)
            areas.append([r['area'], r['region']])
        cs = []
        for c in (r['species1'], r['species2']):
            if c not in spi:
                spi[c] = len(sp)
                sp.append(c)
            cs.append(spi[c])
        off = (datetime.date.fromisoformat(r['date']) - datetime.date(int(r['season'][:4]), 10, 1)).days
        rows[r['season']].append([aidx[r['area']], off, r['hunters'], r['ducks'], r['geese'], cs[0], cs[1]])
    src = {}
    for doc, f in state.get('files', {}).items():
        if f.get('status') == 'ok':
            if f['kind'] == 'season':
                src[f['season']] = int(doc)
            else:
                for d in f.get('dates', []):
                    src['%s|%s' % (f['season'], d)] = int(doc)
    latest = max(k[2] for k in recs) if recs else None
    return dict(schema=SCHEMA, latest_hunt_date=latest, last_data_update=state.get('last_data_update'), records=len(recs),
                min_hunters=cfg['ranking_min_hunters'], seasons=seasons, areas=areas, sp=sp,
                spn={k: v[0] for k, v in cfg['species'].items()}, spk={k: v[1] for k, v in cfg['species'].items()},
                regions={k: v['name'] for k, v in cfg['regions'].items()}, rows=rows, src=src)


def week_key(season, date):
    d = datetime.date.fromisoformat(date)
    off = (d - datetime.date(int(season[:4]), 10, 1)).days
    wd = d.weekday()
    sat = off + (3 if wd == 2 else (-1 if wd == 6 else 0))
    return int(sat / 7.0 + 0.5) if sat >= 0 else -int(-sat / 7.0 + 0.5)


def fmt_range(lo, hi):
    a, b = datetime.date.fromisoformat(lo), datetime.date.fromisoformat(hi)
    if a.month == b.month:
        return '%s %d to %d, %d' % (a.strftime('%B'), a.day, b.day, b.year)
    return '%s %d to %s %d, %d' % (a.strftime('%B'), a.day, b.strftime('%B'), b.day, b.year)


def build_summary(recs, cfg):
    """Static HTML for the latest reported week: readable without JavaScript and by search engines."""
    if not recs:
        return ''
    season = max(k[0] for k in recs)
    cur = [r for k, r in recs.items() if k[0] == season]
    lw = max(week_key(season, r['date']) for r in cur)
    wk = [r for r in cur if week_key(season, r['date']) == lw]
    lo, hi = min(r['date'] for r in wk), max(r['date'] for r in wk)
    H, D, G = sum(r['hunters'] for r in wk), sum(r['ducks'] for r in wk), sum(r['geese'] for r in wk)
    by = {}
    for r in wk:
        a = by.setdefault(r['area'], [0, 0, 0])
        a[0] += r['hunters']; a[1] += r['ducks']; a[2] += r['geese']
    mn = cfg['ranking_min_hunters']
    ranked = sorted(by.items(), key=lambda kv: (kv[1][0] < mn, -(kv[1][1] / kv[1][0]) if kv[1][0] else 1))
    e = html.escape
    out = ['<div class="hbt-static">',
           '<p><strong>California refuge hunt results, %s.</strong> %s' % (e(fmt_range(lo, hi)),
            ('Hunters averaged %.2f ducks each across %d reporting areas: %s hunter visits, %s ducks and %s geese.' % (D / H, len(by), format(H, ','), format(D, ','), format(G, ','))) if H else 'No hunter visits were reported.'),
           ' Source: CDFW Waterfowl Hunt Results.</p>',
           '<table><caption>Results by area, %s. Areas with fewer than %d hunter visits are listed last.</caption>' % (e(fmt_range(lo, hi)), mn),
           '<thead><tr><th scope="col">Area</th><th scope="col">Ducks per hunter</th><th scope="col">Hunter visits</th><th scope="col">Ducks</th><th scope="col">Geese</th></tr></thead><tbody>']
    for a, (h, d, g) in ranked:
        out.append('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (e(a), ('%.2f' % (d / h)) if h else 'No hunters', format(h, ','), format(d, ','), format(g, ',')))
    out.append('</tbody></table></div>')
    return ''.join(out)


# ---------------------------------------------------------------- run
def run(data_dir, cfg, fetcher, now=None, recheck_days=7):
    now = now or datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    stamp = now.isoformat().replace('+00:00', 'Z')
    os.makedirs(data_dir, exist_ok=True)
    state_p = os.path.join(data_dir, 'state.json')
    state = load_json(state_p, {'files': {}})
    recs = load_records(data_dir)
    before = records_csv(recs)
    event = dict(time=stamp, result='ok', new=[], revised=[], unchanged=0, failed=[], rows_added=0, rows_changed=0, notes=[])

    def finish(code):
        state['last_source_check'] = stamp
        state['last_check_result'] = event['result']
        if event['result'] in ('updated', 'no_change'):
            state['last_successful_check'] = stamp
            state['consecutive_failures'] = 0
        else:
            state['consecutive_failures'] = state.get('consecutive_failures', 0) + 1
            state['last_error'] = dict(time=stamp, result=event['result'], detail=(event['notes'] + [x['label'] + ': ' + x['error'] for x in event['failed']])[:5])
        atomic_write(state_p, json.dumps(state, indent=1, sort_keys=True))
        latest = max((k[2] for k in recs), default=None)
        lag = (now.date() - datetime.date.fromisoformat(latest)).days if latest else None
        in_season = now.month >= 10 or now.month <= 2
        status = dict(last_source_check=stamp, last_check_result=event['result'], last_successful_check=state.get('last_successful_check'),
                      consecutive_failures=state.get('consecutive_failures', 0), last_error=state.get('last_error'),
                      last_data_update=state.get('last_data_update'), latest_hunt_date=latest, records=len(recs),
                      stale=bool(in_season and lag is not None and lag > cfg.get('stale_after_days', 12)),
                      failed=[f['label'] for f in event['failed']], source_docs=sorted(event.get('docs', [])))
        atomic_write(os.path.join(data_dir, 'dataset', 'status.json'), json.dumps(status, indent=1))
        ds_file = os.path.join(data_dir, 'dataset', 'tracker.json')
        if os.path.exists(ds_file):
            # The public copy the tracker page can read when the WordPress plugin is not installed: data plus current status.
            pub = json.load(open(ds_file, encoding='utf-8'))
            pub['status'] = {k: v for k, v in status.items() if k not in ('source_docs', 'last_error')}
            atomic_write(os.path.join(data_dir, 'dataset', 'public.json'), json.dumps(pub, separators=(',', ':')))
        with open(os.path.join(data_dir, 'history.jsonl'), 'a', encoding='utf-8') as f:
            f.write(json.dumps(event) + '\n')
        os.makedirs(os.path.join(data_dir, 'logs'), exist_ok=True)
        with open(os.path.join(data_dir, 'logs', 'ingest.log'), 'a', encoding='utf-8') as f:
            f.write('%s %s new=%d revised=%d unchanged=%d failed=%d rows_added=%d rows_changed=%d latest=%s%s\n' % (
                stamp, event['result'], len(event['new']), len(event['revised']), event['unchanged'], len(event['failed']),
                event['rows_added'], event['rows_changed'], latest, ''.join(' | ' + str(x) for x in (event['notes'] + [y['label'] + ': ' + y['error'] for y in event['failed']])[:5])))
        return code, event

    try:
        page = fetcher.get(cfg['source_url']).decode('utf-8', 'ignore')
    except SourceUnavailable as e:
        event['result'] = 'source_unavailable'
        event['notes'].append(str(e))
        return finish(2)
    reports = discover(page, cfg['min_season'])
    if not reports:
        event['result'] = 'source_unavailable'
        event['notes'].append('CDFW page loaded but no hunt-result links were found; the page layout may have changed.')
        return finish(2)
    event['docs'] = [r['doc'] for r in reports]
    current = max(r['season'] for r in reports)
    for rep in reports:
        f = state['files'].get(rep['doc'])
        if f and f.get('status') == 'ok' and rep['season'] != current:
            last = datetime.datetime.fromisoformat(f['last_checked'].replace('Z', '+00:00'))
            if (now - last).days < recheck_days:
                event['unchanged'] += 1
                continue
        try:
            data = fetcher.get(rep['url'])
        except SourceUnavailable as e:
            event['failed'].append(dict(doc=rep['doc'], label=rep['label'], error='download failed: %s' % e))
            continue
        sha = hashlib.sha256(data).hexdigest()
        if f and f.get('sha256') == sha and f.get('status') == 'ok':
            f['last_checked'] = stamp
            event['unchanged'] += 1
            continue
        try:
            rows, notes = parse_report(pdf_to_text(data), rep['season'], cfg)
        except ReportInvalid as e:
            event['failed'].append(dict(doc=rep['doc'], label=rep['label'], error=str(e)))
            if f:
                f['last_error'] = dict(time=stamp, sha256=sha, error=str(e))
            else:
                state['files'][rep['doc']] = dict(kind=rep['kind'], season=rep['season'], label=rep['label'], url=rep['url'], status='failed',
                                                  last_error=dict(time=stamp, sha256=sha, error=str(e)), last_checked=stamp)
            continue
        atomic_write(os.path.join(data_dir, 'archive', '%s_%s.pdf' % (rep['doc'], sha[:12])), data)
        added = changed = 0
        for r in rows:
            r['source_doc'] = rep['doc']
            key = (r['season'], r['area'], r['date'])
            old = recs.get(key)
            if old is None:
                recs[key] = r
                added += 1
            elif any(str(old[k]) != str(r[k]) for k in ('hunters', 'ducks', 'geese', 'species1', 'species2')):
                event['notes'].append('revised %s %s: %s/%s/%s -> %s/%s/%s' % (r['area'], r['date'], old['hunters'], old['ducks'], old['geese'], r['hunters'], r['ducks'], r['geese']))
                recs[key] = r
                changed += 1
        (event['revised'] if f and f.get('sha256') else event['new']).append(rep['label'])
        event['rows_added'] += added
        event['rows_changed'] += changed
        event['notes'] += ['%s: %s' % n for n in notes if n[0] not in ('no_result',)][:40]
        state['files'][rep['doc']] = dict(kind=rep['kind'], season=rep['season'], label=rep['label'], url=rep['url'], sha256=sha, status='ok',
                                          rows=len(rows), dates=sorted({str(week_key(rep['season'], r['date'])) for r in rows}),
                                          first_seen=(f or {}).get('first_seen', stamp), last_checked=stamp,
                                          versions=(f or {}).get('versions', []) + [dict(sha256=sha, time=stamp)])
    after = records_csv(recs)
    if after != before:
        state['last_data_update'] = stamp
        atomic_write(os.path.join(data_dir, 'records.csv'), after)
    ds_p = os.path.join(data_dir, 'dataset', 'tracker.json')
    if after != before or not os.path.exists(ds_p):
        atomic_write(ds_p, json.dumps(build_dataset(recs, state, cfg), separators=(',', ':')))
        atomic_write(os.path.join(data_dir, 'dataset', 'summary.html'), build_summary(recs, cfg))
    if event['failed']:
        event['result'] = 'validation_failed'
        return finish(1)
    event['result'] = 'updated' if after != before else 'no_change'
    return finish(0)


class PushRejected(Exception):
    """The site answered, but not with the JSON the tracker plugin sends back."""


def push(data_dir, endpoint, user, app_password, tries=4, pause=20):
    """Send the dataset, status and static summary to the WordPress endpoint.

    Retries on network errors, timeouts, 5xx/429/403 answers and on answers that are not
    the plugin's JSON (an empty body or an HTML page from the host in front of WordPress).
    """
    for i in range(tries):
        last = i == tries - 1
        try:
            return _push(data_dir, endpoint, user, app_password)
        except urllib.error.HTTPError as e:
            print('push attempt %d: HTTP %s' % (i + 1, e.code), file=sys.stderr)
            if last or not (e.code >= 500 or e.code in (403, 429)):
                raise
        except PushRejected as e:
            print('push attempt %d: %s' % (i + 1, e), file=sys.stderr)
            if last:
                raise
        except (urllib.error.URLError, OSError) as e:
            print('push attempt %d: %s' % (i + 1, e), file=sys.stderr)
            if last:
                raise
        time.sleep(pause * (i + 1))


def _push(data_dir, endpoint, user, app_password):
    body = json.dumps(dict(dataset=json.load(open(os.path.join(data_dir, 'dataset', 'tracker.json'))),
                           status=json.load(open(os.path.join(data_dir, 'dataset', 'status.json'))),
                           summary=open(os.path.join(data_dir, 'dataset', 'summary.html'), encoding='utf-8').read())).encode('utf-8')
    req = urllib.request.Request(endpoint, data=body, method='POST', headers={
        'Content-Type': 'application/json', 'Accept': 'application/json', 'User-Agent': 'HuntBumsRefugeTracker/1.0',
        'Authorization': 'Basic ' + base64.b64encode(('%s:%s' % (user, app_password)).encode()).decode()})
    with urllib.request.urlopen(req, timeout=60) as r:
        status, ctype = r.status, r.headers.get('Content-Type', '')
        text = r.read().decode('utf-8', 'replace')
    try:
        out = json.loads(text.lstrip('\ufeff').strip())
    except ValueError:
        out = None
    if not isinstance(out, dict) or 'dataset' not in out:
        raise PushRejected('site answered HTTP %s (%s, %d bytes) without the tracker reply: %r'
                           % (status, ctype or 'no content type', len(text), ' '.join(text.split())[:200]))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('command', choices=['run', 'push', 'status'])
    ap.add_argument('--data', default=os.path.join(HERE, '..', 'data'))
    ap.add_argument('--config')
    a = ap.parse_args(argv)
    cfg = load_cfg(a.config)
    if a.command == 'run':
        code, ev = run(a.data, cfg, HttpFetcher(cfg['user_agent']))
        print(json.dumps(ev, indent=1))
        return code
    if a.command == 'push':
        print(json.dumps(push(a.data, os.environ['HB_WP_ENDPOINT'], os.environ['HB_WP_USER'], os.environ['HB_WP_APP_PASSWORD'])))
        return 0
    print(open(os.path.join(a.data, 'dataset', 'status.json')).read())
    return 0


if __name__ == '__main__':
    sys.exit(main())
