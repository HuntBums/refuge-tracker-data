#!/usr/bin/env python3
"""Builds dispatch-popup.html from the popup that was live on huntbums.com on Dec 23, 2026.

Every change is an exact text replacement that must match once, so the build
stops if the source differs from what the changes were written against.
Run: python3 build.py
"""
import pathlib, sys

HERE = pathlib.Path(__file__).parent
src = (HERE / 'popup-live-2026-12-23.html').read_text(encoding='utf-8')
out = src

def swap(old, new, count=1):
    global out
    n = out.count(old)
    if n != count:
        sys.exit('build stopped: expected %d match(es), found %d for:\n%s' % (count, n, old[:160]))
    out = out.replace(old, new)

# ---------- 1. Settings: which popups are live ----------
swap("""  var PREVIEW  = /[?&]hbpop=(v2|b)\\b/.test(window.location.search) || !!window.hbpopPreview;
  var AB_ON    = true; /* true gives half of new visitors popup B (email field on the first screen) and half popup A (this popup as it stands) */
  var VARIANT  = /[?&]hbpop=b\\b/.test(window.location.search) ? 'b' : 'a';""",
"""  var PREVIEW  = /[?&]hbpop=(v2|b|c)\\b/.test(window.location.search) || !!window.hbpopPreview;
  /* WHICH POPUPS ARE LIVE. Change this one line.
       'ab'  half of new visitors get A (pick a lane first), half get B (email field first). The test running since Dec 2026.
       'bc'  half get B, half get C (B's layout with an offer matched to the page). Run this once B has beaten A.
       'c'   everyone gets C.
       'a'   everyone gets A, no test.
     C can be previewed on any page with ?hbpop=c. A preview sends and tracks nothing. */
  var TEST_MODE = 'ab';
  /* true makes the refuge tracker page offer the refuge numbers by email every week.
     Only turn it on once that weekly email is really being sent. */
  var REFUGE_WEEKLY = false;
  /* true gives the signup cards inside articles and the signup at the end of articles the offer for the article's lane,
     in place of "Stay in Season." Set to false to leave them as they are. */
  var MATCH_ARTICLE_FORMS = true;
  var AB_ON    = TEST_MODE === 'ab' || TEST_MODE === 'bc';
  var AB_COOKIE = TEST_MODE === 'bc' ? 'hbpop_ab2' : 'hbpop_ab';
  var PVQ      = (window.location.search.match(/[?&]hbpop=(v2|b|c)\\b/) || [])[1] || '';
  var VARIANT  = (PVQ === 'b' || PVQ === 'c') ? PVQ : (PVQ === 'v2' ? 'a' : (TEST_MODE === 'c' ? 'c' : (TEST_MODE === 'bc' ? 'b' : 'a')));
  var BTN_LABEL = 'Join the Crew';
  var openReason = '';""")
swap("if (V2 || (PREVIEW && VARIANT !== 'b')) {", "if (V2 || (PREVIEW && VARIANT === 'a')) {")

# ---------- 2. Offers per lane (popup C, the article signup blocks) ----------
swap("""  function tie(s){""",
"""  /* Offers for popup C and the article signup blocks. Each names pieces from COPY above, which are all published. */
  var OFFER = {
    'Waterfowl':         {a: 'Get Our 2026 Duck Gun,', b: 'Load & Wader Picks.', sub: 'Six shotguns the crew has hunted with. 20 steel loads compared. Free in your first email.'},
    'Big Game':          {a: 'Get the Crew’s', b: 'Big Game Guides.', sub: 'Starts with what you actually need to saddle hunt. Rifle and optic reviews follow as they publish. Free.'},
    'Bird Hunting':      {a: 'Get Our Upland Shotgun', b: '& Turkey Guides.', sub: '25 upland shotguns by gauge and bird. Turkey hunting for beginners. Free in your first email.'},
    'Firearms and Gear': {a: 'Read the Review', b: 'Before You Buy.', sub: 'Rifle, shotgun, pistol, and optic reviews from the crew that shot them. Free in your inbox.'},
    'All of it':         {a: 'Get the Guides', b: 'for How You Hunt.', sub: 'Gun and gear reviews, buyer’s guides, and season dates from the Hunt Bums crew. Free in your inbox.'}
  };
  var REFUGE_PATH = '/california-refuge-hunt-results';
  var REFUGE_OFFER = {a: 'Get the Refuge Numbers', b: 'Every Week.', sub: 'New California refuge hunt results in your inbox when they post, plus the crew’s duck gun, load, and wader picks. Free.', btn: 'Send Me the Numbers'};
  var onRefuge = REFUGE_WEEKLY && window.location.pathname.indexOf(REFUGE_PATH) === 0;
  var lanePicked = false;
  function pageLane(){
    var l = (document.getElementById('hbt-nl-form') || {getAttribute: function(){ return ''; }}).getAttribute('data-lane') || '';
    return OFFER[l] ? l : 'All of it';
  }
  function offerFor(lane){
    if (onRefuge && !lanePicked) return REFUGE_OFFER;
    return OFFER[lane] || OFFER['All of it'];
  }

  function tie(s){""")

# ---------- 3. Cookies that last (Safari drops script-set cookies after 7 days) ----------
swap("""  function track(name, params){""",
"""  /* Safari keeps a cookie set by script for 7 days at most. The site sets these again itself
     (plugin "Hunt Bums Dispatch cookies"), which lasts. Without the plugin this quietly does nothing. */
  var KEEP = ['hbpop_subscribed', 'hbpop_ab', 'hbpop_ab2'];
  function keepCookies(force){
    if (PREVIEW || !window.fetch) return;
    try {
      var has = false;
      for (var i = 0; i < KEEP.length; i++) { if (cookie(KEEP[i])) has = true; }
      if (!has) return;
      if (!force && window.sessionStorage.getItem('hbpop_keep') === '1') return;
      window.fetch('/wp-json/huntbums/v1/dispatch-keep', {method: 'POST', credentials: 'same-origin'})
        .then(function(r){ if (r.ok) { try { window.sessionStorage.setItem('hbpop_keep', '1'); } catch(e){} } })['catch'](function(){});
    } catch(e){}
  }
  function track(name, params){""")
swap("""    if (arrivedFromEmail()) { setCookie('hbpop_subscribed', '1', 365); return true; }""",
     """    if (arrivedFromEmail()) { setCookie('hbpop_subscribed', '1', 365); keepCookies(true); return true; }""")

# ---------- 4. Tracking: every test event says how the popup opened ----------
swap("""    if (AB_ON) track('dispatch_popup_view_' + VARIANT, {page_path: path});""",
     """    openReason = typeof reason === 'string' ? reason : 'auto';
    /* trigger "link" means the reader pressed Get The Dispatch. Leave those out when comparing popups. */
    if (AB_ON) track('dispatch_popup_view_' + VARIANT, {page_path: path, trigger: openReason});""")
swap("""if (AB_ON) track('dispatch_popup_typing_' + VARIANT, {});""",
     """if (AB_ON) track('dispatch_popup_typing_' + VARIANT, {trigger: openReason});""")
swap("""    track('generate_lead', {form_name: 'dispatch_popup', lane: hunts});
    if (AB_ON) track('dispatch_popup_signup_' + VARIANT, {lane: hunts});""",
     """    track('generate_lead', {form_name: 'dispatch_popup', lane: hunts, popup: VARIANT, trigger: openReason});
    if (AB_ON) track('dispatch_popup_signup_' + VARIANT, {lane: hunts, trigger: openReason});
    keepCookies(true);""")
swap("""          track('generate_lead', {form_name: 'article_dispatch', lane: lane});""",
     """          track('generate_lead', {form_name: 'article_dispatch', lane: lane});
          keepCookies(true);""")
swap("""      fd.append('_mc4wp_form_element_id', VARIANT === 'b' ? 'hbpop-form-b' : 'hbpop-form');""",
     """      fd.append('_mc4wp_form_element_id', (VARIANT === 'c' && onRefuge && !lanePicked) ? 'hbpop-form-refuge' : (VARIANT === 'c' ? 'hbpop-form-c' : (VARIANT === 'b' ? 'hbpop-form-b' : 'hbpop-form')));""")
swap("""    btn.disabled = false; btn.textContent = 'Join the Crew';""",
     """    btn.disabled = false; btn.textContent = BTN_LABEL;""")

# ---------- 4b. Anyone who signs up through an article form is remembered, so the popup leaves them alone ----------
swap("""      return mcPost(input, b).then(function(res){
        var body = res.state === 'unknown'""",
"""      return mcPost(input, b).then(function(res){
        if (res.state === 'ok') { setCookie('hbpop_subscribed', '1', 365); triggered = true; keepCookies(true); }
        var body = res.state === 'unknown'""")

# ---------- 5. Popup C: B's layout, offer matched to the page ----------
swap("""  if (AB_ON && !PREVIEW) {
    var abc = cookie('hbpop_ab');
    if (abc !== 'a' && abc !== 'b') { abc = Math.random() < 0.5 ? 'a' : 'b'; setCookie('hbpop_ab', abc, 90); }
    VARIANT = abc;
  }
  if (VARIANT === 'b') {
    pop.className += ' hbpop-b';""",
"""  if (AB_ON && !PREVIEW) {
    var abX = TEST_MODE === 'bc' ? 'b' : 'a', abY = TEST_MODE === 'bc' ? 'c' : 'b';
    var abc = cookie(AB_COOKIE);
    if (abc !== abX && abc !== abY) { abc = Math.random() < 0.5 ? abX : abY; setCookie(AB_COOKIE, abc, 90); }
    VARIANT = abc;
  }
  keepCookies(false);
  var paintOffer = function(){};
  if (VARIANT === 'b' || VARIANT === 'c') {
    pop.className += VARIANT === 'c' ? ' hbpop-b hbpop-c' : ' hbpop-b';""")
swap("""        c.addEventListener('click', function(){ hunts = n[0]; bPaint(); });""",
     """        c.addEventListener('click', function(){ hunts = n[0]; lanePicked = true; bPaint(); paintOffer(); });""")
swap("""    bPaint();
    emailEl.addEventListener('focus', function(){ if (isMobile) pop.classList.add('hbpop-typing'); });""",
"""    bPaint();
    if (VARIANT === 'c') {
      var cTitle = $('hbpop-title'), cSpans = cTitle ? cTitle.getElementsByTagName('span') : [];
      var cPriv = form.querySelector('.hbpop__privacy'), cSkip = $('hbpop-skip1');
      if (cPriv) cPriv.innerHTML = '<strong>15,000+ hunters</strong> get The Dispatch. Our reviews aren’t for sale. No spam. Unsubscribe anytime.';
      if (cSkip) cSkip.textContent = 'No thanks';
      paintOffer = function(){
        var o = offerFor(hunts);
        if (cSpans.length > 1) { cSpans[0].textContent = o.a; cSpans[1].textContent = o.b; }
        if (bSub) bSub.textContent = tie(o.sub);
        BTN_LABEL = o.btn || 'Send Me the Guides';
        if (!btn.disabled) btn.textContent = BTN_LABEL;
      };
      paintOffer();
    }
    emailEl.addEventListener('focus', function(){ if (isMobile) pop.classList.add('hbpop-typing'); });""")

# ---------- 6. Article signups carry the lane offer ----------
swap("""  /* Triggers
     The popup shows once per page view:""",
"""  /* Article signups. The article template adds signup cards partway down each article and a signup section at the end,
     all headed "Stay in Season." This gives them the offer for the article's lane. They keep their own senders and tracking. */
  (function(){
    if (!MATCH_ARTICLE_FORMS) return;
    function paintArticle(){
      try {
        var endForm = document.getElementById('hbt-nl-form');
        if (!endForm) return;
        var o = offerFor(pageLane()), label = o.btn || 'Send Me the Guides', head = o.a + ' ' + o.b;
        var sec = endForm.closest ? endForm.closest('.hbt-dispatch') : null;
        if (sec && !sec.getAttribute('data-hb-offer')) {
          sec.setAttribute('data-hb-offer', '1');
          var eh = sec.querySelector('#hbt-nl-h'), ed = sec.querySelector('.hbt-ddek'), eb = sec.querySelector('#hbt-nl-btn');
          if (eh) eh.textContent = head;
          if (ed) ed.textContent = tie(o.sub + ' Join 15,000+ hunters who get The Dispatch.');
          if (eb) eb.textContent = label;
        }
        var cards = document.querySelectorAll('.hbt-inl');
        for (var i = 0; i < cards.length; i++) {
          var c = cards[i];
          if (c.getAttribute('data-hb-offer')) continue;
          c.setAttribute('data-hb-offer', '1');
          var cb = c.querySelector('.hbt-inl-copy b'), cs = c.querySelector('.hbt-inl-copy span'), cbtn = c.querySelector('.hbt-inl-form button');
          if (cb) cb.textContent = head;
          if (cs) cs.textContent = tie(o.sub);
          if (cbtn) cbtn.textContent = label;
        }
      } catch(e){}
    }
    /* The cards are added by a script further down the page, so paint now, when the page has been read, and once it has loaded. */
    paintArticle();
    document.addEventListener('DOMContentLoaded', paintArticle);
    window.addEventListener('load', paintArticle);
  })();

  /* Triggers
     The popup shows once per page view:""")

# ---------- 7. Styles for popup C and the article block ----------
swap("""<script>
(function(){
  var pop = document.getElementById('hbpop');""",
"""<style id="hbpop-c-css">
/* Popup C: B's layout with a headline that names what the reader gets */
#hbpop.hbpop-c .hbpop__deck{display:none!important}
#hbpop.hbpop-c .hbpop__h{font-size:40px!important;line-height:1!important;margin-bottom:12px!important}
#hbpop.hbpop-c .hbpop__sub{font-size:17px!important}
#hbpop.hbpop-c .hbpop__privacy strong{color:#F4EFE2!important;font-weight:700!important}
@media(max-width:768px){
#hbpop.hbpop-c .hbpop__h{font-size:31px!important;margin-bottom:10px!important}
#hbpop.hbpop-c .hbpop__h span{display:block}
#hbpop.hbpop-c .hbpop__sub{font-size:16px!important}
#hbpop.hbpop-c .hbpop__photoline{display:none!important}
#hbpop.hbpop-c .hbpop__photo{min-height:64px!important;height:64px!important}
#hbpop.hbpop-c.hbpop-typing .hbpop__h{font-size:24px!important}
#hbpop.hbpop-c.hbpop-typing .hbpop__h span{display:inline}
#hbpop.hbpop-c.hbpop-typing .hbpop__sub{display:block!important;font-size:14.5px!important;margin-bottom:10px!important}
}
@media(max-width:380px){#hbpop.hbpop-c .hbpop__h{font-size:27px!important}}
</style>

<script>
(function(){
  var pop = document.getElementById('hbpop');""")

swap("<!-- HUNT BUMS: THE DISPATCH POPUP (Nov 2026 site styling).",
     "<!-- HUNT BUMS: THE DISPATCH POPUP (Nov 2026 site styling; Dec 23, 2026: popup C, matched offers on article signups, test tracking, lasting cookies).")

(HERE / 'dispatch-popup.html').write_text(out, encoding='utf-8')
print('wrote dispatch-popup.html, %d bytes (source %d)' % (len(out.encode()), len(src.encode())))
