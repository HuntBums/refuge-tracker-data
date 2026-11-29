"""Ingestion tests. Run with: python -m pytest tests -q   (needs pdftotext for the two real-PDF fixtures)"""
import datetime, json, os, sys
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'ingest'))
import hb_ingest as H

FX = os.path.join(os.path.dirname(__file__), 'fixtures')
SRC = 'https://wildlife.ca.gov/Hunting/Waterfowl'
HEAD = '2026-2027 Waterfowl Hunt Results\n AREA NAME DATE # OF HUNTERS # OF DUCKS # OF GEESE # OF WATERFOWL AVERAGE #1 SPECIES #2 SPECIES\n'


def link(doc, label):
    return '<li><a href="https://nrm.dfg.ca.gov/FileHandler.ashx?DocumentID=%s&amp;inline">%s</a></li>' % (doc, label)


def page(*links):
    return ('<html><h3>Hunt Results</h3><ul>%s</ul></html>' % ''.join(links)).encode()


def text(body, head=HEAD):
    return b'TEXT:' + (head + body).encode()


class Fake:
    def __init__(self, files, down=()):
        self.files, self.down, self.calls = files, set(down), []

    def get(self, url):
        self.calls.append(url)
        key = SRC if url == SRC else url.split('DocumentID=')[1].split('&')[0]
        if key in self.down or key not in self.files:
            raise H.SourceUnavailable(url)
        return self.files[key]


@pytest.fixture(autouse=True)
def text_fixtures(monkeypatch):
    real = H.pdf_to_text

    def fake(data):
        return data[5:].decode() if data.startswith(b'TEXT:') else real(data)
    monkeypatch.setattr(H, 'pdf_to_text', fake)


@pytest.fixture
def cfg():
    return H.load_cfg()


def at(day):
    return datetime.datetime(2026, 11, day, 12, 0, tzinfo=datetime.timezone.utc)


W1 = text('Colusa   11/11   50   100   2   102   2.0  0.0  2.0  MALL  AGWT\nDelevan  11/11   80   200   0   200   2.5  0.0  2.5  NSHO\n')
W2 = text('Colusa   11/18   51   141   3   144   2.8  0.1  2.8  NSHO  RNDU\nDelevan  11/18  126   385   8   393   3.1  0.1  3.1  NSHO  GADW\n')
L1, L2 = link('101', 'Waterfowl Hunt Results - November 11-15, 2026'), link('102', 'Waterfowl Hunt Results - November 18-22, 2026')


def dataset(d):
    return open(os.path.join(d, 'dataset', 'tracker.json'), 'rb').read()


def test_new_report_then_already_processed(tmp_path, cfg):
    d = str(tmp_path)
    code, ev = H.run(d, cfg, Fake({SRC: page(L1), '101': W1}), now=at(16))
    assert (code, ev['result'], ev['rows_added']) == (0, 'updated', 2)
    first = dataset(d)
    code, ev = H.run(d, cfg, Fake({SRC: page(L1), '101': W1}), now=at(17))            # same report again
    assert (code, ev['result'], ev['rows_added'], ev['rows_changed']) == (0, 'no_change', 0, 0)
    assert dataset(d) == first                                                       # byte-identical: idempotent
    code, ev = H.run(d, cfg, Fake({SRC: page(L2, L1), '101': W1, '102': W2}), now=at(24))   # a new week appears
    assert (code, ev['result'], ev['rows_added'], ev['new']) == (0, 'updated', 2, ['Waterfowl Hunt Results - November 18-22, 2026'])
    st = json.load(open(os.path.join(d, 'dataset', 'status.json')))
    assert st['latest_hunt_date'] == '2026-11-18' and st['records'] == 4
    assert st['last_source_check'] > st['last_data_update'] or st['last_source_check'] == st['last_data_update']


def test_revised_report_same_url(tmp_path, cfg):
    d = str(tmp_path)
    H.run(d, cfg, Fake({SRC: page(L1), '101': W1}), now=at(16))
    revised = text('Colusa   11/11   50   110   2   112   2.2  0.0  2.2  MALL  AGWT\nDelevan  11/11   80   200   0   200   2.5  0.0  2.5  NSHO\n')
    code, ev = H.run(d, cfg, Fake({SRC: page(L1), '101': revised}), now=at(17))
    assert code == 0 and ev['revised'] and ev['rows_changed'] == 1 and ev['rows_added'] == 0
    recs = H.load_records(d)
    assert len(recs) == 2 and recs[('2026-27', 'Colusa', '2026-11-11')]['ducks'] == 110
    st = json.load(open(os.path.join(d, 'state.json')))
    assert len(st['files']['101']['versions']) == 2                                   # both file hashes kept
    assert len(os.listdir(os.path.join(d, 'archive'))) == 2                           # both originals archived


def test_duplicate_records(tmp_path, cfg):
    d = str(tmp_path)
    dup = text('Colusa 11/11 50 100 2 102 2.0 0.0 2.0 MALL\nColusa 11/11 50 100 2 102 2.0 0.0 2.0 MALL\nDelevan 11/11 80 200 0 200\nDelevan 11/11 62 135 4 139\n')
    code, ev = H.run(d, cfg, Fake({SRC: page(L1), '101': dup}), now=at(16))
    recs = H.load_records(d)
    assert code == 0 and len(recs) == 2
    assert recs[('2026-27', 'Delevan', '2026-11-11')]['hunters'] == 80                # first line kept
    assert any('conflicting_duplicate_kept_first' in n for n in ev['notes'])
    # the same rows arriving again from a second file (season archive) add nothing
    arch = link('900', '2026-2027 Waterfowl Hunt Results (PDF)')
    code, ev = H.run(d, cfg, Fake({SRC: page(L1, arch), '101': dup, '900': W1}), now=at(17))
    assert len(H.load_records(d)) == 2 and ev['rows_added'] == 0


def test_source_unavailable_keeps_last_good(tmp_path, cfg):
    d = str(tmp_path)
    H.run(d, cfg, Fake({SRC: page(L1), '101': W1}), now=at(16))
    good = dataset(d)
    code, ev = H.run(d, cfg, Fake({}, down=[SRC]), now=at(17))
    assert (code, ev['result']) == (2, 'source_unavailable') and dataset(d) == good
    st = json.load(open(os.path.join(d, 'dataset', 'status.json')))
    assert st['last_check_result'] == 'source_unavailable' and st['latest_hunt_date'] == '2026-11-11'
    assert st['last_data_update'].startswith('2026-11-16') and st['last_source_check'].startswith('2026-11-17')
    # one report fails to download: the rest still load, the run is flagged
    code, ev = H.run(d, cfg, Fake({SRC: page(L2, L1), '101': W1}, down=['102']), now=at(24))
    assert code == 1 and ev['failed'][0]['doc'] == '102' and dataset(d) == good


@pytest.mark.parametrize('bad', [b'<html><body>Error 500</body></html>', b'TEXT:nothing useful here', text('Colusa 11/18 fifty ducks\n' * 1),
                                 text('Atlantis Marsh 11/18 10 20 0 20 2.0\n'), text('Colusa 11/18 50 100\nDelevan 11/18 80 2\nSutter 11/18 3 9\n')])
def test_invalid_report_not_published(tmp_path, cfg, bad):
    d = str(tmp_path)
    H.run(d, cfg, Fake({SRC: page(L1), '101': W1}), now=at(16))
    good = dataset(d)
    code, ev = H.run(d, cfg, Fake({SRC: page(L2, L1), '101': W1, '102': bad}), now=at(24))
    assert code == 1 and ev['result'] == 'validation_failed' and ev['failed'][0]['error']
    assert dataset(d) == good and len(H.load_records(d)) == 2                          # nothing partial published
    # recovery: CDFW replaces the file with a good one
    code, ev = H.run(d, cfg, Fake({SRC: page(L2, L1), '101': W1, '102': W2}), now=at(25))
    assert code == 0 and len(H.load_records(d)) == 4


def test_missing_species_and_zero_hunters(tmp_path, cfg):
    d = str(tmp_path)
    body = ('Colusa         11/18   51   141   3   144   2.8  0.1  2.8\n'          # no species listed
            'Butte Valley   11/18    0     0   0     0\n'                           # zero hunters: valid row
            'Freitas South  11/18    7     0   0     0   0.0  0.0  0.0\n'           # hunters with zero birds: valid
            'Yolo           11/18   CLOSED\n')                                       # no result: not a zero
    code, ev = H.run(d, cfg, Fake({SRC: page(L2), '102': text(body)}), now=at(24))
    recs = H.load_records(d)
    assert code == 0 and len(recs) == 3 and ('2026-27', 'Yolo', '2026-11-18') not in recs
    assert recs[('2026-27', 'Colusa', '2026-11-18')]['species1'] == ''
    assert recs[('2026-27', 'Butte Valley', '2026-11-18')]['hunters'] == 0
    summary = open(os.path.join(d, 'dataset', 'summary.html')).read()
    assert 'No hunters' in summary and 'ZeroDivision' not in summary
    zero = text('Butte Valley   11/18    0     0   0     0\n')
    code, ev = H.run(str(tmp_path / 'z'), cfg, Fake({SRC: page(L2), '102': zero}), now=at(24))   # a week with no hunters at all
    assert code == 0 and 'No hunter visits were reported' in open(str(tmp_path / 'z' / 'dataset' / 'summary.html')).read()


def test_season_transition(tmp_path, cfg):
    d = str(tmp_path)
    H.run(d, cfg, Fake({SRC: page(L2, L1), '101': W1, '102': W2}), now=at(24))
    # next autumn: last season moves to one archive file, a new season's first week appears
    arch = link('900', '2026-2027 Waterfowl Hunt Results (PDF)')
    new = link('201', 'Waterfowl Hunt Results - October 23-24, 2027')
    full = text('Colusa 11/11 50 100 2 102\nDelevan 11/11 80 200 0 200\nColusa 11/18 51 141 3 144\nDelevan 11/18 126 385 8 393\nColusa 1/30 90 300 20 320\n')
    wk = text('Colusa 10/23 70 210 1 211 3.0 0.0 3.0 MALL GADW\n', head='2027-2028 Waterfowl Hunt Results\n')
    nxt = datetime.datetime(2027, 10, 27, 12, 0, tzinfo=datetime.timezone.utc)
    code, ev = H.run(d, cfg, Fake({SRC: page(new, arch), '201': wk, '900': full}), now=nxt)
    recs = H.load_records(d)
    assert code == 0 and len(recs) == 6
    assert ('2027-28', 'Colusa', '2027-10-23') in recs and ('2026-27', 'Colusa', '2027-01-30') in recs
    ds = json.loads(dataset(d))
    assert ds['seasons'] == ['2026-27', '2027-28'] and ds['latest_hunt_date'] == '2027-10-23'


def test_discover_labels(cfg):
    pg = page(link('1', 'Waterfowl Hunt Results - October 28-November 1, 2026'), link('2', 'Waterfowl Hunt Results - October 21-25 2026'),
              link('3', 'Waterfowl Hunt Results - December 30, 2026 - January 3, 2027'), link('4', '2025-2026 Waterfowl Hunt Results (PDF)'),
              link('5', '2021-2022 Waterfowl Hunt Results (PDF)'), link('6', '2024 Waterfowl Hunter Survey Technical Report (PDF)'),
              link('7', '2023/24 - 2022/23 Comparison Table (PDF)')).decode()
    got = {r['doc']: (r['kind'], r['season']) for r in H.discover(pg, cfg['min_season'])}
    assert got == {'1': ('week', '2026-27'), '2': ('week', '2026-27'), '3': ('week', '2026-27'), '4': ('season', '2025-26')}


def test_real_cdfw_pdfs(tmp_path, cfg):
    """Two real CDFW weekly PDFs, checked against figures read from the printed reports."""
    files = {SRC: page(L2, L1), '101': open(os.path.join(FX, 'week_2026-11-11.pdf'), 'rb').read(), '102': open(os.path.join(FX, 'week_2026-11-18.pdf'), 'rb').read()}
    code, ev = H.run(str(tmp_path), cfg, Fake(files), now=at(24))
    recs = H.load_records(str(tmp_path))
    assert code == 0 and not ev['failed']
    r = recs[('2026-27', 'Delevan', '2026-11-22')]
    assert (r['hunters'], r['ducks'], r['geese'], r['species1'], r['species2']) == (103, 169, 4, 'NSHO', 'AMWI')
    r = recs[('2026-27', 'Colusa', '2026-11-18')]
    assert (r['hunters'], r['ducks'], r['geese'], r['species1'], r['species2']) == (51, 141, 3, 'NSHO', 'RNDU')
    wk = [x for k, x in recs.items() if k[2] >= '2026-11-18']
    assert (sum(x['hunters'] for x in wk), sum(x['ducks'] for x in wk), sum(x['geese'] for x in wk)) == (4119, 6531, 120)
    assert not any('total_mismatch' in n for n in ev['notes'])


def test_status_tracks_success_failures_and_staleness(tmp_path, cfg):
    d = str(tmp_path)
    H.run(d, cfg, Fake({SRC: page(L1), '101': W1}), now=at(16))
    st = json.load(open(os.path.join(d, 'dataset', 'status.json')))
    assert st['last_successful_check'].startswith('2026-11-16') and st['consecutive_failures'] == 0 and st['stale'] is False
    assert st['source_docs'] == ['101']
    H.run(d, cfg, Fake({}, down=[SRC]), now=at(17))
    H.run(d, cfg, Fake({}, down=[SRC]), now=at(18))
    st = json.load(open(os.path.join(d, 'dataset', 'status.json')))
    assert st['consecutive_failures'] == 2 and st['last_successful_check'].startswith('2026-11-16')
    assert st['last_error']['result'] == 'source_unavailable'
    # results through Nov 11, checked Nov 30 in season: flagged stale
    H.run(d, cfg, Fake({SRC: page(L1), '101': W1}), now=at(30))
    st = json.load(open(os.path.join(d, 'dataset', 'status.json')))
    assert st['stale'] is True and st['consecutive_failures'] == 0
    log = open(os.path.join(d, 'logs', 'ingest.log')).read().splitlines()
    assert len(log) == 4 and ' source_unavailable ' in log[1] and ' updated ' in log[0]


def test_push_retries_then_succeeds(tmp_path, cfg, monkeypatch):
    d = str(tmp_path)
    H.run(d, cfg, Fake({SRC: page(L1), '101': W1}), now=at(16))
    calls = []

    def flaky(*a):
        calls.append(1)
        if len(calls) < 3:
            raise H.urllib.error.URLError('connection reset')
        return {'dataset': 'updated'}
    monkeypatch.setattr(H, '_push', flaky)
    monkeypatch.setattr(H.time, 'sleep', lambda s: None)
    assert H.push(d, 'https://example.test/wp-json/x', 'u', 'p') == {'dataset': 'updated'} and len(calls) == 3


def test_push_does_not_retry_a_refusal(tmp_path, cfg, monkeypatch):
    calls = []

    def refuse(*a):
        calls.append(1)
        raise H.urllib.error.HTTPError('u', 422, 'refused', {}, None)
    monkeypatch.setattr(H, '_push', refuse)
    with pytest.raises(H.urllib.error.HTTPError):
        H.push(str(tmp_path), 'u', 'u', 'p')
    assert len(calls) == 1


def test_public_copy_carries_data_and_status(tmp_path, cfg):
    d = str(tmp_path)
    H.run(d, cfg, Fake({SRC: page(L1), '101': W1}), now=at(16))
    pub = json.load(open(os.path.join(d, 'dataset', 'public.json')))
    ds = json.load(open(os.path.join(d, 'dataset', 'tracker.json')))
    assert pub['rows'] == ds['rows'] and pub['status']['last_check_result'] == 'updated' and 'source_docs' not in pub['status']
    H.run(d, cfg, Fake({}, down=[SRC]), now=at(17))
    pub = json.load(open(os.path.join(d, 'dataset', 'public.json')))
    assert pub['rows'] == ds['rows'] and pub['status']['last_check_result'] == 'source_unavailable'
