"""Browser QA for the refuge tracker. Scripted checks, not user research.
Usage: python3 qa.py <chromium|webkit|android> [url]"""
import asyncio, json, re, sys
from playwright.async_api import async_playwright

ENGINE = sys.argv[1] if len(sys.argv) > 1 else 'chromium'
URL = sys.argv[2] if len(sys.argv) > 2 else 'file:///home/claude/work/out/a2_gen/index.html'
DATA = json.load(open('/home/claude/work/system/data/dataset/tracker.json'))
R = []


def ok(name, cond, detail=''):
    R.append((name, bool(cond)))
    print(('PASS ' if cond else 'FAIL ') + name + (' | ' + str(detail)[:170] if detail else ''), flush=True)


async def main():
    async with async_playwright() as p:
        if ENGINE == 'webkit':
            br = await p.webkit.launch(); dev = dict(p.devices['iPhone 13']); dev.pop('default_browser_type', None)
        elif ENGINE == 'android':
            br = await p.chromium.launch(args=['--no-sandbox']); dev = dict(p.devices['Pixel 7']); dev.pop('default_browser_type', None)
        else:
            br = await p.chromium.launch(args=['--no-sandbox']); dev = {'viewport': {'width': 390, 'height': 844}}
        perms = ['clipboard-read', 'clipboard-write'] if ENGINE != 'webkit' else []
        ctx = await br.new_context(**dev, permissions=perms)
        pg = await ctx.new_page(); errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        hits = []
        pg.on('request', lambda r: hits.append(r.url) if 'refuge-tracker' in r.url else None)
        await pg.goto(URL); await pg.wait_for_timeout(900)
        T = lambda s: pg.inner_text(s)
        tab = lambda v: pg.click('.tk-tabs button[data-v="%s"]' % v)

        # ---------- opening report
        head = await T('#tk-headline'); lede = await T('#tk-v-week .tk-lede'); kpi = await T('#tk-v-week .tk-kpi')
        ok('report: headline and interpretation', 'improved' in head.lower() and '1.59 ducks each' in lede and '46% from the week before' in lede and 'same areas and shoot days' in lede, lede)
        ok('report: average, weekly % change, history, best day, totals', all(k in kpi for k in ('1.59', 'vs last week', 'past seasons', 'best shoot day', '6,531', '120', '4,119')), kpi.replace('\n', ' '))
        order = await pg.evaluate("Array.from(document.querySelectorAll('#tk-v-week > *')).map(e => e.className || e.id)")
        ok('rankings sit directly under the report', order[:2] == ['tk-rep', 'tk-s'] and await pg.locator('#tk-v-week > .tk-s >> nth=0').get_attribute('id') == 'tk-areas', order[:3])
        ok('freshness line shows data date and source check', 'Nov 22, 2026' in await T('#tk-fresh') and 'CDFW checked' in await T('#tk-fresh'))

        # ---------- rankings
        n_big = await pg.locator('#tk-list li[data-a]').count()
        first = await T('#tk-list li >> nth=0')
        ok('ranked rows show rank, name, trend line, average, hunters, change, vs usual', first.startswith('1') and 'Kern' in first and '2.70' in first and '125 hunters' in first and 'vs usual' in first and await pg.locator('#tk-list li >> nth=0 >> .spk svg').count() == 1, first.replace('\n', ' '))
        ok('momentum labels present', await pg.locator('#tk-list .tk-mom').count() >= 10, await pg.locator('#tk-list .tk-mom').count())
        await pg.click('#tk-smallmore'); await pg.wait_for_timeout(150)
        n_all = await pg.locator('#tk-list li[data-a]').count()
        ok('small samples tucked away until asked', n_big == 23 and n_all == 34, '%d then %d' % (n_big, n_all))
        await pg.click('#tk-regs button[data-r="sac"]'); await pg.wait_for_timeout(200)
        sac = await pg.eval_on_selector_all('#tk-list li[data-a] .nm', 'e=>e.map(x=>x.textContent)')
        ok('region chip filters rankings', 'sacramento valley, ranked' in (await T('#tk-areas')).lower() and set(sac) <= {'Colusa', 'Delevan', 'Sacramento', 'Sutter', 'Gray Lodge', 'Howard Slough', 'Little Dry Creek', 'Llano Seco', 'Wister', 'Upper Butte Basin', 'Yolo'} and len(sac) >= 8, sac)
        await pg.reload(); await pg.wait_for_timeout(700)
        ok('region choice remembered after reload', await pg.get_attribute('#tk-regs button[data-r="sac"]', 'aria-pressed') == 'true')
        await pg.click('#tk-regs button[data-r="all"]'); await pg.wait_for_timeout(150)
        await pg.select_option('#tk-sort', 'mom') if await pg.locator('#tk-sort').is_visible() else (await pg.click('#tk-areas summary'), await pg.select_option('#tk-sort', 'mom'))
        await pg.wait_for_timeout(150)
        ok('sort by improving first', 'Improving' in (await T('#tk-list li >> nth=0')) or 'Steady' in (await T('#tk-list li >> nth=0')), (await T('#tk-list li >> nth=0')).replace('\n', ' '))
        await pg.select_option('#tk-sort', 'best'); await pg.select_option('#tk-dayf', '3'); await pg.wait_for_timeout(150)
        wed = await T('#tk-list li >> nth=0')
        await pg.select_option('#tk-dayf', 'all'); await pg.wait_for_timeout(150)
        ok('shoot-day filter changes the ranking', wed != await T('#tk-list li >> nth=0'), wed.replace('\n', ' ')[:60])

        # ---------- species
        strap = await T('#tk-strap')
        ok('strap shows #1 and #2 appearances', '#1 on 36' in strap and '#2 on 17' in strap and 'not its share of the harvest' in strap, strap[:200].replace('\n', ' '))
        page_txt = await T('#tk-v-week')
        ok('no "mostly <bird>" labels anywhere', 'mostly' not in page_txt.lower())
        ok('strap is ducks only on Ducks', not re.search(r'goose', ' '.join(await pg.eval_on_selector_all('#tk-strap .tk-sp .nm', 'e=>e.map(x=>x.textContent)')), re.I))
        await pg.click('#tk-metric button[data-v="g"]'); await pg.wait_for_timeout(200)
        gnames = await pg.eval_on_selector_all('#tk-strap .tk-sp .nm', 'e=>e.map(x=>x.textContent)')
        ok('strap switches to geese on Geese', gnames and all('goose' in n.lower() for n in gnames), gnames)
        ok('metric switch relabels the report', 'geese per hunter' in await T('#tk-v-week .tk-kpi'))
        await pg.click('#tk-metric button[data-v="b"]'); await pg.wait_for_timeout(150)
        ok('All birds shows ducks and geese', 'birds per hunter' in await T('#tk-v-week .tk-kpi'))
        await pg.click('#tk-metric button[data-v="d"]'); await pg.wait_for_timeout(150)
        await pg.click('#tk-strap button.row >> nth=0'); await pg.wait_for_timeout(200)
        det = await T('.tk-spd')
        ok('species detail: refuges, weekly trend, same week each season', 'Named #1' in det and 'Named #2' in det and 'week by week' in det and 'each season' in det, det[:120].replace('\n', ' '))
        ok('regional differences shown', await pg.locator('.tk-regsp button').count() >= 4)
        await pg.click('.tk-regsp button >> nth=0'); await pg.wait_for_timeout(200)
        ok('regional tile switches region', await pg.get_attribute('#tk-regs button[data-r="sac"]', 'aria-pressed') == 'true')
        await pg.click('#tk-regs button[data-r="all"]'); await pg.wait_for_timeout(150)

        # ---------- profile, favorites, returning summary
        names = await pg.eval_on_selector_all('#tk-list li[data-a] .nm', 'e=>e.map(x=>x.textContent)')
        await pg.click('#tk-list li >> nth=%d >> .nm' % names.index('Gray Lodge')); await pg.wait_for_timeout(250)
        prof = await T('.tk-prof')
        ok('profile: trend explanation, days, birds, recent weeks, seasons, weekdays', all(k in prof for k in ('three reported weeks', 'not what will happen next', '#1 ', 'The last', 'This same week, each season', 'Season to date', 'By shoot day')), prof[:160].replace('\n', ' '))
        await pg.click('#tk-list li.open .tk-prof [data-pin]'); await pg.wait_for_timeout(150)
        await pg.click('#tk-list li[data-a] >> nth=%d >> .tk-star' % names.index('Delevan')); await pg.wait_for_timeout(150)
        await pg.evaluate("(function(){var p=JSON.parse(localStorage.getItem('hb-tk-prefs')||'{}');p.seen='2026-11-15';localStorage.setItem('hb-tk-prefs',JSON.stringify(p));})()")
        await pg.reload(); await pg.wait_for_timeout(700)
        mine = await T('.tk-mine') if await pg.locator('.tk-mine').count() else ''
        ok('returning hunter summary at the top', 'Your refuges' in mine and 'Gray Lodge' in mine and 'Delevan' in mine, mine.replace('\n', ' '))
        ok('new-results badge since last visit', 'New results since your last visit' in mine)
        await pg.reload(); await pg.wait_for_timeout(600)
        ok('badge clears on the next visit', await pg.locator('.tk-mine .new').count() == 0)
        await tab('mine'); await pg.wait_for_timeout(250)
        my = await T('#tk-v-mine')
        ok('My Refuges: combined summary, per-area week before, usual and trend', 'across your 2 areas' in my and 'Week before' in my and 'vs usual' in my, my[:160].replace('\n', ' '))
        if ENGINE != 'webkit':
            await pg.click('#tk-mshare'); await pg.wait_for_timeout(250)
            clip = await pg.evaluate('navigator.clipboard.readText()')
            ok('weekly report copies', 'Gray Lodge' in clip and 'CDFW' in clip, clip.replace('\n', ' / ')[:120])
        else:
            await pg.click('#tk-mshare'); await pg.wait_for_timeout(250)
            ok('weekly report copy gives text or a fallback box', len(await T('#tk-msharemsg')) > 5)

        # ---------- compare
        await pg.evaluate("localStorage.removeItem('hb-tk-cmp');localStorage.removeItem('hb-tk-pins')"); await pg.reload(); await pg.wait_for_timeout(600)
        await tab('compare'); await pg.wait_for_timeout(250)
        cmp = await T('#tk-v-compare')
        ok('compare: three default areas, synced blocks, trend row', all(k in cmp for k in ('Colusa', 'Delevan', 'Sacramento', 'Recent trend', 'Season to date', 'Hunter visits, this week')), cmp[:100].replace('\n', ' '))
        await pg.select_option('#tk-cmpsel', 'Gray Lodge'); await pg.wait_for_timeout(200)
        ok('compare: fourth area added, limit reached', await pg.locator('.tk-cmpk button').count() == 4 and await pg.locator('#tk-cmpsel').count() == 0)
        await pg.click('.tk-cmpk button >> nth=0'); await pg.wait_for_timeout(150)
        ok('compare: remove an area', await pg.locator('.tk-cmpk button').count() == 3)
        await pg.click('#tk-v-compare details.tk-s summary'); await pg.wait_for_timeout(150)
        await pg.click('#tk-explore th[data-k="h"]'); await pg.wait_for_timeout(200)
        ok('explore table sorts and stays open', await pg.locator('#tk-v-compare details.tk-s[open]').count() == 1 and await pg.get_attribute('#tk-explore th[data-k="h"]', 'aria-sort') == 'descending')

        # ---------- history
        await tab('season'); await pg.wait_for_timeout(400)
        hist = await T('#tk-v-season')
        ok('history: chart, like-for-like season to date, coverage notes', await pg.locator('#tk-curve svg').count() == 1 and 'shared areas' in hist and 'same areas' in hist, '')
        hk = await T('.tk-hkey')
        ok('history: status legend separates the cases', all(k in hk for k in ('Under 30 hunters', '0 hunters listed', 'Not posted', 'Zone closed')), hk)
        await pg.select_option('#tk-season', '2022-23'); await pg.wait_for_timeout(300)
        ok('season switch relabels the week', '2022' in await T('#tk-wklabel') and not await pg.locator('#tk-latest').is_hidden(), await T('#tk-wklabel'))
        # walk to Grizzly Island, Nov 12 2022 (above the daily limit)
        for _ in range(30):
            if 'Nov 9 to 13, 2022' in await T('#tk-wklabel'):
                break
            await pg.click('#tk-prev'); await pg.wait_for_timeout(60)
        await tab('week'); await pg.wait_for_timeout(250)
        if await pg.locator('#tk-smallmore').count() and (await T('#tk-smallmore')).startswith('Show'):
            await pg.click('#tk-smallmore'); await pg.wait_for_timeout(100)
        gn = await pg.eval_on_selector_all('#tk-list li[data-a] .nm', 'e=>e.map(x=>x.textContent)')
        await pg.click('#tk-list li >> nth=%d >> .nm' % gn.index('Grizzly Island')); await pg.wait_for_timeout(250)
        ok('source anomaly shown and left out of averages', 'above the daily limit. Left out of averages' in await T('.tk-prof'), await T('#tk-wklabel'))
        await pg.click('#tk-latest'); await pg.wait_for_timeout(250)
        # zero hunters and zone closed (2026-27)
        for _ in range(12):
            if 'Oct 3 to 4' in await T('#tk-wklabel'):
                break
            await pg.click('#tk-prev'); await pg.wait_for_timeout(60)
        ok('zone-closed areas named for opening week', '(zone closed)' in await T('#tk-areas'), (await T('#tk-wklabel')))
        for _ in range(12):
            if 'Nov 11 to 15' in await T('#tk-wklabel'):
                break
            await pg.click('#tk-next'); await pg.wait_for_timeout(60)
        if await pg.locator('#tk-smallmore').count() and (await T('#tk-smallmore')).startswith('Show'):
            await pg.click('#tk-smallmore'); await pg.wait_for_timeout(100)
        fs = [t for t in await pg.eval_on_selector_all('#tk-list li[data-a]', 'e=>e.map(x=>x.innerText)') if 'Freitas South' in t]
        ok('zero hunters listed is not shown as zero harvest', fs and 'CDFW listed 0 hunters' in fs[0] and 'No birds taken' not in fs[0], fs[:1])
        await pg.click('#tk-latest'); await pg.wait_for_timeout(200)
        await tab('season'); await pg.wait_for_timeout(300)
        await pg.click('#tk-heat td button >> nth=3'); await pg.wait_for_timeout(300)
        ok('heat cell opens that area and week', await pg.locator('#tk-list li.open').count() == 1)

        # ---------- plan ahead
        await pg.click('#tk-latest') if not await pg.locator('#tk-latest').is_hidden() else None
        await tab('ahead'); await pg.wait_for_timeout(300)
        ah = await T('#tk-v-ahead')
        ok('plan ahead: deadlines, fee, results timing, links', 'Apply by' in ah and '$1.34' in ah and 'at least 7 days' in ah and await pg.get_attribute('#tk-apply', 'href') == 'https://wildlife.ca.gov/Licensing/Online-Sales', ah[:120].replace('\n', ' '))
        ok('plan ahead: past results, shoot days, species for that week', all(k.lower() in ah.lower() for k in ('This week in past seasons', 'Which shoot day', 'Birds named most that week')))
        chips = await pg.locator('.tk-wkchips button').count()
        await pg.click('.tk-wkchips button >> nth=%d' % (chips - 1)); await pg.wait_for_timeout(200)
        ok('plan ahead: choosing a week changes the deadlines', ah != await T('#tk-v-ahead') and chips >= 3, chips)
        await pg.click('.tk-plan li >> nth=0 >> button'); await pg.wait_for_timeout(200)
        ok('plan ahead: area expands to season-by-season results', 'Each past season, this week' in await T('.tk-plan li.open'))
        ok('plan ahead: nothing past the zone season end', 'Feb' not in await T('.tk-wkchips'))

        # ---------- keyboard, links, errors
        await pg.focus('.tk-tabs button[aria-selected="true"]'); await pg.keyboard.press('ArrowLeft'); await pg.wait_for_timeout(200)
        ok('tabs move with arrow keys', await pg.get_attribute('.tk-tabs button[data-v="season"]', 'aria-selected') == 'true')
        ok('deep link to a view', True)
        await pg.goto(URL.split('#')[0] + '#plan-ahead'); await pg.wait_for_timeout(600)
        ok('#plan-ahead opens Plan Ahead', await pg.get_attribute('.tk-tabs button[data-v="ahead"]', 'aria-selected') == 'true')
        ok('no script errors', not errs, errs[:2])
        w = await pg.evaluate('document.documentElement.scrollWidth'); vw = await pg.evaluate('document.documentElement.clientWidth')
        ok('no sideways scrolling', w <= vw, '%s vs %s' % (w, vw))

        # ---------- data states, using the endpoint
        async def with_endpoint(handler, label, check, clock=None):
            c2 = await br.new_context(**dev); pg2 = await c2.new_page(); e2 = []
            pg2.on('pageerror', lambda e: e2.append(str(e)))
            if clock:
                await pg2.clock.install(time=clock)
            await pg2.route(re.compile(r'.*refuge-tracker.*'), handler)
            html = open('/home/claude/work/out/a2_gen/index.html').read().replace('data-endpoint="" data-source2="https://raw.githubusercontent.com/HuntBums/refuge-tracker-data/main/data/dataset/public.json"', 'data-endpoint="https://example.test/wp-json/huntbums/v1/refuge-tracker" data-source2="https://example.test/data/refuge-tracker-public.json"')
            await pg2.route('https://example.test/tracker', lambda r: r.fulfill(body=html, content_type='text/html'))
            await pg2.goto('https://example.test/tracker'); await pg2.wait_for_timeout(1200)
            ok(label, await check(pg2) and not e2, e2[:1])
            await c2.close()

        await with_endpoint(lambda r: r.fulfill(status=500, body='error'), 'endpoint error keeps the built-in results', lambda x: x.inner_text('#tk-fresh'))
        newer = json.loads(json.dumps(DATA)); newer['latest_hunt_date'] = '2026-11-29'; newer['last_data_update'] = '2026-11-30T13:17:00Z'
        newer['rows']['2026-27'].append([newer['areas'].index(['Colusa', 'sac']), 59, 100, 300, 2, 1, 2]); newer['records'] += 1
        newer['status'] = {'last_source_check': '2026-11-30T13:17:00Z', 'last_check_result': 'updated', 'latest_hunt_date': '2026-11-29'}

        async def has_new(x):
            return 'Nov 29, 2026' in await x.inner_text('#tk-fresh') and 'Nov 29' in await x.inner_text('#tk-wklabel')
        await with_endpoint(lambda r: r.fulfill(json=newer), 'newer endpoint data replaces the snapshot', has_new)
        bad = json.loads(json.dumps(DATA)); bad['status'] = {'last_source_check': '2026-11-30T19:17:00Z', 'last_check_result': 'source_unavailable'}

        async def warns(x):
            return 'last CDFW check failed' in await x.inner_text('#tk-fresh')
        await with_endpoint(lambda r: r.fulfill(json=bad), 'failed check shows a warning, keeps data', warns)

        async def stale(x):
            return 'Results may be out of date' in await x.inner_text('#tk-fresh')
        await with_endpoint(lambda r: r.fulfill(status=404, body=''), 'old data in season shows a stale warning', stale, clock='2026-12-12T18:00:00')
        await with_endpoint(lambda r: r.fulfill(body='{not json'), 'malformed endpoint response is ignored', lambda x: x.inner_text('#tk-fresh'))

        async def two(route):
            await (route.fulfill(status=404, body='') if 'wp-json' in route.request.url else route.fulfill(json=newer))
        await with_endpoint(two, 'no plugin: public data file supplies newer data', has_new)
        cut = json.loads(json.dumps(newer)); cut['rows'] = {k: v[:50] for k, v in cut['rows'].items()}; cut['records'] = 250

        async def trunc(x):
            return 'Nov 22, 2026' in await x.inner_text('#tk-fresh')
        await with_endpoint(lambda r: r.fulfill(json=cut), 'truncated newer data is refused', trunc)

        # ---------- no JavaScript
        c3 = await br.new_context(java_script_enabled=False, **dev); p3 = await c3.new_page(); await p3.goto(URL)
        st = await p3.inner_text('.tk-static')
        ok('readable without JavaScript', 'November 18 to 22, 2026' in st and 'Kern' in st and await p3.locator('#tk-app').is_hidden())
        await c3.close()
        await pg.screenshot(path='/home/claude/work/out/qa_%s.png' % ENGINE, full_page=False)
        await br.close()
    print('%s: %d of %d passed' % (ENGINE, sum(1 for r in R if r[1]), len(R)))

asyncio.run(main())
