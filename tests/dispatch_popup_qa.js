/* Browser checks for divi/dispatch-popup/dispatch-popup.html.
   Loads real huntbums.com pages with the built popup block swapped in for the live one.
   Every signup request is answered here and never reaches the site, so no address is subscribed.
   Run: node tests/dispatch_popup_qa.js [screenshot folder] */
const { chromium, devices } = require('playwright');
const fs = require('fs'), path = require('path'), { execFile } = require('child_process');
/* Pages are downloaded with curl, which follows this machine's proxy settings, then served to the browser with the popup block swapped. */
const pageCache = {};
function getPage(url, ua) {
  const key = ua + ' ' + url;
  if (!pageCache[key]) pageCache[key] = new Promise((res, rej) => execFile('curl', ['-sSL', '--http1.1', '-m', '40', '--retry', '2', '-A', ua, url], { maxBuffer: 1 << 26 }, (e, out) => e ? rej(e) : res(out)));
  return pageCache[key];
}
const BUILT = fs.readFileSync(path.join(__dirname, '../divi/dispatch-popup/dispatch-popup.html'), 'utf8');
const SHOTS = process.argv[2] || '';
const SITE = 'https://huntbums.com';
const PHONE = { ...devices['iPhone 13'], defaultBrowserType: undefined };
const DESK = { viewport: { width: 1440, height: 900 } };
const LOADS = '/best-waterfowl-loads/', GUN = '/the-best-duck-hunting-shotgun/', UPLAND = '/choosing-the-best-upland-shotgun-a-complete-guide-for-pheasant-quail-chukar-hunters/', REFUGE = '/california-refuge-hunt-results/', WADERS = '/best-heated-waders/';
let fails = 0; const lines = [];
function ok(name, cond, extra) { lines.push((cond ? 'PASS ' : 'FAIL ') + name + (cond || extra === undefined ? '' : '  -> ' + JSON.stringify(extra))); if (!cond) fails++; }

async function open(browser, dev, url, opts = {}) {
  const ctx = await browser.newContext(dev);
  if (opts.cookies) await ctx.addCookies(opts.cookies.map(c => ({ name: c[0], value: c[1], domain: 'huntbums.com', path: '/' })));
  const page = await ctx.newPage();
  const rec = { posts: [], keep: 0, errors: [], other: 0 };
  /* The site's caching plugin sends a page beacon that is answered here with a stand-in, which its own script then trips on. That is not the popup's. */
  page.on('pageerror', e => { if (!/wp-rocket|beacon/i.test(String(e.stack))) rec.errors.push(String(e.message).slice(0, 200) + ' @ ' + String(e.stack).split('\n').slice(1, 3).join(' | ').slice(0, 300)); });
  await page.addInitScript(() => {
    window.__ev = []; const dl = []; const push = dl.push.bind(dl);
    dl.push = function (a) { try { if (a && a[0] === 'event') window.__ev.push([a[1], a[2] || {}]); else if (a && a.event) window.__ev.push([a.event, a]); } catch (e) {} return push(a); };
    window.dataLayer = dl;
  });
  await page.route('**/*', async route => {
    const req = route.request();
    if (req.method() === 'POST') {
      if (req.url().includes('/huntbums/v1/dispatch-keep')) { rec.keep++; return route.fulfill({ status: 200, contentType: 'application/json', body: '{"kept":[]}' }); }
      const body = req.postData() || '';
      if (body.includes('_mc4wp_form_id')) {
        const f = {}; for (const m of body.matchAll(/name="([^"]+)"\r\n\r\n([^\r]*)\r\n/g)) f[m[1]] = m[2];
        rec.posts.push(f);
        return route.fulfill({ status: 200, contentType: 'application/json', body: '{"hb_dispatch":true,"errors":[]}' });
      }
      rec.other++; return route.fulfill({ status: 200, contentType: 'application/json', body: '{}' }); /* the site's own page beacons */
    }
    if (req.resourceType() === 'document' && req.url().startsWith(SITE)) {
      const html = await getPage(req.url(), req.headers()['user-agent'] || 'Mozilla/5.0');
      const a = html.indexOf('<!-- HUNT BUMS: THE DISPATCH POPUP'), endMark = '<!-- /HUNT BUMS: THE DISPATCH POPUP -->', b = html.indexOf(endMark);
      if (a < 0 || b < 0) { rec.errors.push('popup block not found in page'); return route.fulfill({ status: 200, contentType: 'text/html; charset=UTF-8', body: html }); }
      let block = BUILT;
      if (opts.mode) block = block.replace("var TEST_MODE = 'ab';", "var TEST_MODE = '" + opts.mode + "';");
      if (opts.refuge) block = block.replace('var REFUGE_WEEKLY = false;', 'var REFUGE_WEEKLY = true;');
      if (opts.mode && !block.includes("var TEST_MODE = '" + opts.mode + "';")) rec.errors.push('mode not applied');
      return route.fulfill({ status: 200, contentType: 'text/html; charset=UTF-8', body: html.slice(0, a) + block + html.slice(b + endMark.length) });
    }
    return route.continue();
  });
  await page.goto(SITE + url, { waitUntil: 'domcontentloaded', timeout: 30000 });
  return { ctx, page, rec };
}
const shown = page => page.evaluate(() => !!document.querySelector('#hbpop.hbpop-show'));
async function waitPop(page, ms = 4000) { try { await page.waitForSelector('#hbpop.hbpop-show', { timeout: ms }); await page.waitForTimeout(900); return true; } catch (e) { return false; } }
const popState = page => page.evaluate(() => { const p = document.getElementById('hbpop'); const q = s => (p.querySelector(s) || {}).innerText || ''; return { cls: p.className, title: q('#hbpop-title').replace(/\s+/g, ' '), sub: q('#hbpop-step1 .hbpop__sub').replace(/\u00a0/g, ' '), btn: q('#hbpop-submit'), skip: q('#hbpop-skip1'), priv: q('.hbpop__privacy'), pressed: q('.hbpop__chip[aria-pressed=true]'), step: p.getAttribute('data-step') || '1', cookie: document.cookie }; });
async function shot(page, name, loc) { if (!SHOTS) return; const o = { path: path.join(SHOTS, name + '.png') }; if (loc) await page.locator(loc).screenshot(o); else await page.screenshot(o); }

const cases = {
  /* 1. As pasted (TEST_MODE 'ab'): the running test behaves as before, by the natural trigger */
  async asPasted(b) {
    const { page, rec, ctx } = await open(b, PHONE, LOADS);
    let up = false; for (let i = 0; i < 16 && !up; i++) { await page.mouse.wheel(0, 700); await page.waitForTimeout(1000); up = await shown(page); }
    await page.waitForTimeout(400);
    const s = await popState(page); const ab = (s.cookie.match(/hbpop_ab=([ab])/) || [])[1];
    ok('as pasted: popup opens on its usual trigger', up);
    ok('as pasted: visitor gets A or B and keeps it in hbpop_ab', ab === 'a' || ab === 'b', s.cookie);
    ok('as pasted: popup shown matches the cookie, never C', /hbpop-c/.test(s.cls) === false && /hbpop-b/.test(s.cls) === (ab === 'b'), s.cls);
    ok('as pasted: A and B keep their headline and button', s.title === 'NEVER OUT OF SEASON.' && s.btn.toUpperCase() === 'JOIN THE CREW', s);
    const ev = await page.evaluate(() => window.__ev);
    const v = ev.find(e => e[0] === 'dispatch_popup_view_' + ab);
    ok('as pasted: test view event carries the trigger', !!v && ['scroll', 'time', 'scrollup'].includes(v[1].trigger), ev);
    ok('as pasted: lasting-cookie call made once', rec.keep === 1, rec.keep);
    ok('as pasted: no script errors', rec.errors.length === 0, rec.errors);
    await ctx.close();
  },
  /* 2. Header button opens count as trigger "link" */
  async linkTrigger(b) {
    const { page, rec, ctx } = await open(b, PHONE, LOADS);
    await page.waitForTimeout(800);
    const had = await page.evaluate(() => { const a = document.querySelector('a.hbm-dd[href$="#dispatch"]'); if (!a) return false; a.click(); return true; });
    const up = had && await waitPop(page);
    const ev = await page.evaluate(() => window.__ev); const v = ev.find(e => /^dispatch_popup_view_[ab]$/.test(e[0]));
    ok('Get The Dispatch button: popup opens and the test event says trigger "link"', up && !!v && v[1].trigger === 'link', { had, up, ev });
    ok('Get The Dispatch button: no script errors', rec.errors.length === 0, rec.errors);
    await ctx.close();
  },
  /* 3. Popup C preview on four kinds of page */
  async previewC(b) {
    const want = [
      ['c-home-desktop', DESK, '/?hbpop=c', 'GET THE GUIDES FOR HOW YOU HUNT.', 'ALL OF IT'],
      ['c-home-phone', PHONE, '/?hbpop=c', 'GET THE GUIDES FOR HOW YOU HUNT.', 'ALL OF IT'],
      ['c-waterfowl-phone', PHONE, LOADS + '?hbpop=c', 'GET OUR 2026 DUCK GUN, LOAD & WADER PICKS.', 'WATERFOWL'],
      ['c-waterfowl-desktop', DESK, WADERS + '?hbpop=c', 'GET OUR 2026 DUCK GUN, LOAD & WADER PICKS.', 'WATERFOWL'],
      ['c-gear-phone', PHONE, GUN + '?hbpop=c', 'READ THE REVIEW BEFORE YOU BUY.', 'FIREARMS & GEAR'],
      ['c-gear-desktop', DESK, UPLAND + '?hbpop=c', 'READ THE REVIEW BEFORE YOU BUY.', 'FIREARMS & GEAR'],
    ];
    await Promise.all(want.map(async ([name, dev, url, title, lane]) => {
      const { page, rec, ctx } = await open(b, dev, url);
      const up = await waitPop(page); const s = await popState(page);
      ok(name + ': opens with the page offer', up && s.title.toUpperCase() === title && s.pressed.toUpperCase() === lane, s);
      ok(name + ': button, decline and proof line', s.btn.toUpperCase() === 'SEND ME THE GUIDES' && s.skip === 'No thanks' && /15,000\+ hunters/.test(s.priv) && !/past issues/i.test(s.priv), s);
      /* On a phone the card slides up 40px as it opens. Measure once it has settled. */
      await page.waitForFunction(() => getComputedStyle(document.getElementById('hbpop-card')).transform.replace(/[^0-9,.-]/g, '').split(',').pop() === '0', null, { timeout: 4000 }).catch(() => {});
      const fit = await page.evaluate(() => { const c = document.getElementById('hbpop-card'), r = c.getBoundingClientRect(), e = document.getElementById('hbpop-email').getBoundingClientRect(), k = document.getElementById('hbpop-skip1').getBoundingClientRect(), t = document.getElementById('hbpop-title'); return { cardScrolls: c.scrollHeight > c.clientHeight + 1, emailOnScreen: e.top > 0 && e.bottom < innerHeight, skipOnScreen: k.top + 26 <= innerHeight, skip: [Math.round(k.top), Math.round(k.bottom), innerHeight, Math.round(r.bottom), c.className], titleOverflow: t.scrollWidth > t.clientWidth + 1, top: r.top }; });
      ok(name + ': everything fits without scrolling', !fit.cardScrolls && fit.emailOnScreen && fit.skipOnScreen && !fit.titleOverflow, fit);
      await shot(page, name);
      if (name === 'c-waterfowl-phone') {
        await page.locator('.hbpop__chip', { hasText: 'Big Game' }).click(); const s2 = await popState(page);
        ok('picking another lane swaps the offer', s2.title.toUpperCase() === 'GET THE CREW’S BIG GAME GUIDES.' && s2.pressed.toUpperCase() === 'BIG GAME', s2);
        await page.locator('#hbpop-email').fill('a@b.co'); await page.locator('#hbpop-submit').click(); await page.waitForTimeout(1200);
        ok('preview sends nothing', rec.posts.length === 0 && rec.keep === 0 && (await page.evaluate(() => window.__ev.filter(e => /dispatch|generate_lead/.test(e[0])).length)) === 0, rec);
      }
      ok(name + ': no script errors', rec.errors.length === 0, rec.errors);
      await ctx.close();
    }));
  },
  /* 4. TEST_MODE 'c': a full signup through popup C */
  async signupC(b) {
    const { page, rec, ctx } = await open(b, DESK, LOADS + '?hbpop=test', { mode: 'c' });
    const up = await waitPop(page); const s = await popState(page);
    ok("mode 'c': everyone gets C, no test cookie", up && /hbpop-c/.test(s.cls) && !/hbpop_ab/.test(s.cookie), s);
    await page.locator('#hbpop-email').fill('not-an-email'); await page.locator('#hbpop-submit').click(); await page.waitForTimeout(300);
    const e1 = await page.evaluate(() => [document.getElementById('hbpop-err').innerText, document.getElementById('hbpop-submit').innerText]);
    ok("mode 'c': bad address is refused and the button keeps its new label", /doesn.t look right/.test(e1[0]) && e1[1].toUpperCase() === 'SEND ME THE GUIDES' && rec.posts.length === 0, e1);
    await page.locator('#hbpop-email').fill('qa-check@example.com'); await page.locator('#hbpop-submit').click(); await page.waitForTimeout(900);
    const s2 = await popState(page); const p = rec.posts[0] || {};
    ok("mode 'c': signup reaches the success screen", s2.step === '3' && /hbpop_subscribed=1/.test(s2.cookie), s2);
    ok("mode 'c': sends the address, lane, form 103833 and its own form name", rec.posts.length === 1 && p.EMAIL === 'qa-check@example.com' && p.HUNTS === 'Waterfowl' && p._mc4wp_form_id === '103833' && p._mc4wp_form_element_id === 'hbpop-form-c', rec.posts);
    const ev = await page.evaluate(() => window.__ev); const g = ev.find(e => e[0] === 'generate_lead');
    ok("mode 'c': signup event names the popup; no test events outside a test", !!g && g[1].popup === 'c' && g[1].form_name === 'dispatch_popup' && !ev.some(e => /dispatch_popup_(view|signup|typing)_/.test(e[0])), ev);
    ok("mode 'c': lasting-cookie call after signup", rec.keep >= 1, rec.keep);
    ok("mode 'c': no script errors", rec.errors.length === 0, rec.errors);
    await ctx.close();
  },
  /* 5. TEST_MODE 'bc': B against C under a new cookie, old A/B cookie ignored */
  async modeBC(b) {
    const seen = {};
    await Promise.all([0, 1, 2, 3, 4, 5, 6, 7].map(async i => {
      const { page, rec, ctx } = await open(b, i % 2 ? PHONE : DESK, '/crew/?hbpop=test', { mode: 'bc', cookies: [['hbpop_ab', 'a']] });
      const up = await waitPop(page); const s = await popState(page); const v = (s.cookie.match(/hbpop_ab2=([bc])/) || [])[1];
      seen[v] = (seen[v] || 0) + 1;
      const ev = await page.evaluate(() => window.__ev);
      if (!(up && (v === 'b' || v === 'c') && /hbpop-b/.test(s.cls) && /hbpop-c/.test(s.cls) === (v === 'c') && ev.some(e => e[0] === 'dispatch_popup_view_' + v) && rec.errors.length === 0)) seen.bad = [s, ev, rec.errors];
      await ctx.close();
    }));
    ok("mode 'bc': each visitor gets B or C, stored in hbpop_ab2, with matching events", !seen.bad && (seen.b || 0) + (seen.c || 0) === 8, seen);
    lines.push('     (split over 8 visitors: B ' + (seen.b || 0) + ', C ' + (seen.c || 0) + ')');
  },
  /* 6. Article signups: the template's own cards and end section get the lane offer; nothing is added */
  async articleForms(b) {
    const pages = [['article-loads-phone', PHONE, LOADS, /^GET OUR 2026 DUCK GUN, LOAD & WADER PICKS\.$/i], ['article-loads-desktop', DESK, LOADS, /^GET OUR 2026 DUCK GUN/i], ['article-gun-phone', PHONE, GUN, /^READ THE REVIEW BEFORE YOU BUY\.$/i], ['article-edc-desktop', DESK, '/best-edc-setup-2026/', /^READ THE REVIEW/i], ['article-refuge-phone', PHONE, REFUGE, /^GET OUR 2026 DUCK GUN/i]];
    await Promise.all(pages.map(async ([name, dev, url, head]) => {
      const { page, rec, ctx } = await open(b, dev, url, { cookies: [['hbpop_dismissed', '1']] });
      await page.waitForTimeout(1500);
      const d = await page.evaluate(() => { const t = e => e ? e.textContent.replace(/\s+/g, ' ').trim() : null; const cards = [...document.querySelectorAll('.hbt-inl')]; return { cards: cards.map(c => ({ b: t(c.querySelector('.hbt-inl-copy b')), span: t(c.querySelector('.hbt-inl-copy span')), btn: t(c.querySelector('button')), fits: c.scrollWidth <= c.clientWidth + 1, h: c.offsetHeight })), endH: t(document.getElementById('hbt-nl-h')), endDek: t(document.querySelector('.hbt-ddek')), endBtn: t(document.getElementById('hbt-nl-btn')), added: !!document.getElementById('hb-inline'), stale: /Stay in Season/i.test((document.querySelector('.hbt-dispatch') || {}).textContent + cards.map(c => c.textContent).join(' ')), overflowX: document.documentElement.scrollWidth > innerWidth + 1 }; });
      ok(name + ': the cards inside the article carry the lane offer (' + d.cards.length + ' found)', d.cards.length >= 1 && d.cards.every(c => head.test(c.b) && /Free/.test(c.span) && /^Send Me the Guides$/i.test(c.btn)), d.cards);
      ok(name + ': the signup at the end carries it too', head.test(d.endH) && /15,000\+ hunters/.test(d.endDek) && /^Send Me the Guides$/i.test(d.endBtn), d);
      ok(name + ': no "Stay in Season" left, nothing added, cards still fit', !d.stale && !d.added && !d.overflowX && d.cards.every(c => c.fits), d);
      if (d.cards.length) { await page.locator('.hbt-inl').first().scrollIntoViewIfNeeded(); await page.waitForTimeout(500); await page.evaluate(() => { const r = document.querySelector('.hbt-inl').getBoundingClientRect(); scrollBy(0, r.top - (innerHeight - r.height) / 2); }); await page.waitForTimeout(400); await shot(page, name + '-card'); }
      if (name === 'article-loads-desktop') { await page.locator('.hbt-dispatch').scrollIntoViewIfNeeded(); await page.waitForTimeout(500); await shot(page, name + '-end', '.hbt-dispatch'); }
      if (name === 'article-loads-phone' && d.cards.length) {
        const card = page.locator('.hbt-inl').first();
        await card.locator('input[type=email]').fill('qa-check@example.com'); await card.locator('button').click(); await page.waitForTimeout(900);
        const p = rec.posts[0] || {}; const after = await page.evaluate(() => ({ done: !document.querySelector('.hbt-inl .hbt-inl-done').classList.contains('hbt-off'), cookie: document.cookie, ev: window.__ev }));
        ok('article card signup: still sends through the template (address, lane, form 103833)', rec.posts.length === 1 && p.EMAIL === 'qa-check@example.com' && p.HUNTS === 'Waterfowl' && p._mc4wp_form_id === '103833' && p._mc4wp_form_element_id === 'hbt-inl-form', rec.posts);
        ok('article card signup: confirms in place, tracked as before', after.done && after.ev.some(e => e[0] === 'generate_lead' && e[1].form_name === 'article_inline_dispatch'), after);
        ok('article card signup: subscriber is now remembered, so the popup stays away', /hbpop_subscribed=1/.test(after.cookie) && rec.keep >= 1, after.cookie);
      }
      ok(name + ': no script errors', rec.errors.length === 0, rec.errors);
      await ctx.close();
    }));
  },
  /* 7. Subscribers, non-article pages, and the refuge offer */
  async others(b) {
    await Promise.all([
      (async () => {
        const { page, rec, ctx } = await open(b, PHONE, LOADS, { cookies: [['hbpop_subscribed', '1']] });
        for (let i = 0; i < 9; i++) { await page.mouse.wheel(0, 900); await page.waitForTimeout(1000); }
        const r = await page.evaluate(() => ({ block: !!document.getElementById('hb-inline'), pop: !!document.querySelector('#hbpop.hbpop-show'), endH: document.getElementById('hbt-nl-h').innerText }));
        ok('subscriber: no popup, lasting-cookie call made once', !r.pop && rec.keep === 1 && rec.errors.length === 0, { r, rec });
        await ctx.close();
      })(),
      (async () => {
        const { page, rec, ctx } = await open(b, PHONE, REFUGE + '?hbpop=test', { mode: 'c' });
        await waitPop(page); const s = await popState(page);
        ok('refuge page, weekly offer off (as pasted): shows the waterfowl offer', s.title.toUpperCase() === 'GET OUR 2026 DUCK GUN, LOAD & WADER PICKS.', s);
        await ctx.close();
      })(),
      (async () => {
        const { page, rec, ctx } = await open(b, PHONE, REFUGE + '?hbpop=test', { mode: 'c', refuge: true });
        const up = await waitPop(page); const s = await popState(page);
        ok('refuge page, weekly offer on: popup offers the weekly numbers', up && s.title.toUpperCase() === 'GET THE REFUGE NUMBERS EVERY WEEK.' && s.btn.toUpperCase() === 'SEND ME THE NUMBERS', s);
        await shot(page, 'c-refuge-weekly-phone');
        const d = await page.evaluate(() => ({ cards: [...document.querySelectorAll('.hbt-inl')].map(c => c.querySelector('.hbt-inl-copy b').textContent + ' / ' + c.querySelector('button').textContent), end: document.getElementById('hbt-nl-h').textContent }));
        ok('refuge page, weekly offer on: article signups offer it too', d.cards.length >= 1 && d.cards.every(c => /^Get the Refuge Numbers Every Week\. \/ Send Me the Numbers$/.test(c)) && /Refuge Numbers/.test(d.end), d);
        await page.locator('#hbpop-email').fill('qa-check@example.com'); await page.locator('#hbpop-submit').click(); await page.waitForTimeout(900);
        ok('refuge page, weekly offer on: signup is logged as the refuge form', (rec.posts[0] || {})._mc4wp_form_element_id === 'hbpop-form-refuge' && (rec.posts[0] || {}).HUNTS === 'Waterfowl' && rec.errors.length === 0, rec);
        await ctx.close();
      })(),
    ]);
  },
};

(async () => {
  const only = (process.env.ONLY || '').split(',').filter(Boolean);
  const browser = await chromium.launch();
  await Promise.all(Object.keys(cases).filter(k => !only.length || only.includes(k)).map(k => cases[k](browser).catch(e => ok(k + ' ran', false, String(e.message).slice(0, 300)))));
  await browser.close();
  console.log(lines.join('\n')); console.log(fails ? '\n' + fails + ' FAILED' : '\nall passed');
  process.exit(fails ? 1 : 0);
})();
