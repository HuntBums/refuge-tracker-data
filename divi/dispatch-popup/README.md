# The Dispatch popup: popup C, matched offers, test tracking

Built Dec 23, 2026 from the popup that was live on huntbums.com that day.
Nothing here is installed on the site. The steps below install it.

## What is in this folder
- `dispatch-popup.html`: the new popup block. Paste-in replacement for the current one.
- `popup-live-2026-12-23.html`: the popup exactly as it was live. Paste this back to undo.
- `build.py`: makes the first file from the second. Each change is listed in it.
- `previews/`: screenshots of popup C and the article signups.
- `../../wordpress/hb-dispatch-cookies/`: small plugin that makes the popup's cookies last in Safari.

## What changes the moment it is pasted
1. **Article signups get a real offer.** The signup cards inside articles and the signup at the end
   of articles said "Stay in Season." They now name what the reader gets for that article's lane,
   for example "Get Our 2026 Duck Gun, Load & Wader Picks." and "Send Me the Guides".
2. **The popup test is tracked properly.** The A and B view, typing and signup events now say how the
   popup opened (`trigger`). Opens from the Get The Dispatch button are `link`; leave those out when
   comparing A and B.
3. **Subscribers are remembered.** Signing up through an article form now also stops the popup for
   that reader. It did not before.

The popup itself does not change yet: the A/B test keeps running as it was.

## What is ready but off
**Popup C**: B's layout (email field first) with a headline, text and button matched to the page.
Preview it on any page by adding `?hbpop=c` to the address. A preview sends and tracks nothing.

Near the top of the script in `dispatch-popup.html`:

| Setting | As pasted | Change it to |
|---|---|---|
| `TEST_MODE` | `'ab'` (current test) | `'bc'` to test B against C, `'c'` to give everyone C, `'a'` for A only |
| `REFUGE_WEEKLY` | `false` | `true` once a weekly refuge results email is really being sent |
| `MATCH_ARTICLE_FORMS` | `true` | `false` to put "Stay in Season." back on the article signups |

With `'bc'`, visitors are split again under a new cookie (`hbpop_ab2`) and the events are
`dispatch_popup_view_b` / `_c`, `dispatch_popup_typing_b` / `_c`, `dispatch_popup_signup_b` / `_c`.
Popup C signups are logged under the form name `hbpop-form-c` (refuge offer: `hbpop-form-refuge`).

## Install
1. WordPress admin > Divi > Theme Options > Integration > "Add code to the < body >".
2. Find the block that starts `<!-- HUNT BUMS: THE DISPATCH POPUP` and ends
   `<!-- /HUNT BUMS: THE DISPATCH POPUP -->`. Replace all of it with the contents of `dispatch-popup.html`. Save.
3. Clear the page cache (WP Rocket > Clear cache).
4. Optional, for Safari: zip the `wordpress/hb-dispatch-cookies` folder, then Plugins > Add New > Upload, and activate.
   Without it everything else still works.
5. Check: open an article in a private window, add `?hbpop=c` to the address, and sign up with your own address
   through an article card (not in preview) to confirm it lands in Mailchimp.

## Checked, and not checked
Checked in a browser against the real pages, phone and desktop (`tests/dispatch_popup_qa.js`,
results in `test-results/dispatch-popup-qa.txt`): the running A/B test behaves as before, popup C on
home, waterfowl, gear and refuge pages, the B/C split, a full signup through popup C and through an
article card, and the article signups on five pages. The cookie plugin was run against stand-ins
for WordPress (`tests/dispatch_cookies_stub_test.php`).

Not checked: a real signup reaching Mailchimp (every test signup was answered by the test, so no
address was subscribed), the cookie plugin inside the live WordPress, and Safari itself.

Lanes come from the article template. Some waterfowl gear articles, such as the duck shotgun guide,
are filed under Firearms & Gear, so they show the gear offer, not the duck one.
