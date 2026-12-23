<?php
/* Runs the Dispatch cookies plugin against stand-ins for the WordPress functions it calls. php tests/dispatch_cookies_stub_test.php */
define('ABSPATH', '/'); define('DAY_IN_SECONDS', 86400);
$GLOBALS['set'] = array(); $GLOBALS['routes'] = array(); $GLOBALS['nocache'] = 0;
function add_action($h, $f) { if ($h === 'rest_api_init') { $f(); } }
function register_rest_route($ns, $r, $a) { $GLOBALS['routes'][$ns . $r] = $a; }
function is_ssl() { return true; }
function nocache_headers() { $GLOBALS['nocache']++; }
function hbdc_send($n, $v, $o) { $GLOBALS['set'][$n] = array($v, $o); return true; }
class WP_REST_Response { public $data; public $status; function __construct($d, $s) { $this->data = $d; $this->status = $s; } }
require __DIR__ . '/../wordpress/hb-dispatch-cookies/hb-dispatch-cookies.php';
$fail = 0;
function ok($name, $cond) { global $fail; echo ($cond ? 'PASS ' : 'FAIL ') . $name . "\n"; if (!$cond) { $fail++; } }

$route = $GLOBALS['routes']['huntbums/v1/dispatch-keep'] ?? null;
ok('route registered, POST only, open to visitors', $route && $route['methods'] === 'POST' && $route['permission_callback'] === '__return_true');

$_COOKIE = array('hbpop_subscribed' => '1', 'hbpop_ab' => 'b', 'hbpop_ab2' => 'c', 'hbpop_dismissed' => '1', 'other' => 'x');
$r = call_user_func($route['callback']);
ok('sets the three popup cookies again', array_keys($GLOBALS['set']) === array('hbpop_subscribed', 'hbpop_ab', 'hbpop_ab2'));
ok('leaves the 2 day dismissal and other cookies alone', !isset($GLOBALS['set']['hbpop_dismissed']) && !isset($GLOBALS['set']['other']));
$s = $GLOBALS['set']['hbpop_subscribed'][1];
ok('subscribed lasts 365 days', abs($s['expires'] - (time() + 365 * 86400)) < 5);
ok('test cookie lasts 90 days', abs($GLOBALS['set']['hbpop_ab'][1]['expires'] - (time() + 90 * 86400)) < 5);
ok('readable by the popup script, site-wide, Lax, secure', $s['httponly'] === false && $s['path'] === '/' && $s['samesite'] === 'Lax' && $s['secure'] === true);
ok('reply is 200, lists what was kept, not cached', $r->status === 200 && $r->data['kept'] === array('hbpop_subscribed', 'hbpop_ab', 'hbpop_ab2') && $GLOBALS['nocache'] === 1);

$GLOBALS['set'] = array();
$_COOKIE = array('hbpop_subscribed' => 'yes', 'hbpop_ab' => 'c', 'hbpop_ab2' => array('b'), 'hbpop_ab ' => 'a');
$r = call_user_func($route['callback']);
ok('ignores values the popup never sets', $GLOBALS['set'] === array() && $r->data['kept'] === array());

$GLOBALS['set'] = array(); $_COOKIE = array();
$r = call_user_func($route['callback']);
ok('no cookies in, none out', $GLOBALS['set'] === array() && $r->status === 200);
echo $fail ? "\n$fail FAILED\n" : "\nall passed\n"; exit($fail ? 1 : 0);
