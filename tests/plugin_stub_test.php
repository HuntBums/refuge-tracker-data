<?php
// Exercises the plugin's validation and storage logic outside WordPress with minimal stand-ins for WP functions.
define('ABSPATH', '/'); define('DAY_IN_SECONDS', 86400);
$GLOBALS['opt'] = array(); $GLOBALS['mail'] = array(); $GLOBALS['tmpdir'] = sys_get_temp_dir() . '/hbrt_' . getmypid(); @mkdir($GLOBALS['tmpdir']);
class WP_Error { public $m; function __construct($c = '', $m = '') { $this->m = $m; } function get_error_message() { return $this->m; } function add_data($d) {} }
function is_wp_error($x) { return $x instanceof WP_Error; }
function add_action() {} function add_shortcode() {} function do_action() {} function add_filter() {} function register_activation_hook() {} function register_deactivation_hook() {}
function wp_upload_dir() { return array('basedir' => $GLOBALS['tmpdir']); }
function trailingslashit($s) { return rtrim($s, '/') . '/'; }
function wp_mkdir_p($d) { return is_dir($d) || mkdir($d, 0777, true); }
function wp_json_encode($d) { return json_encode($d); }
function get_option($k, $d = false) { return isset($GLOBALS['opt'][$k]) ? $GLOBALS['opt'][$k] : $d; }
function update_option($k, $v) { $GLOBALS['opt'][$k] = $v; }
function sanitize_text_field($s) { return trim(strip_tags((string) $s)); }
function get_transient($k) { return isset($GLOBALS['opt']['t_' . $k]) ? $GLOBALS['opt']['t_' . $k] : false; }
function set_transient($k, $v) { $GLOBALS['opt']['t_' . $k] = $v; } function delete_transient($k) { unset($GLOBALS['opt']['t_' . $k]); }
function wp_mail($to, $s, $b) { $GLOBALS['mail'][] = $s; } function admin_url($p) { return 'https://example.test/wp-admin/' . $p; }
require __DIR__ . '/../wordpress/hb-refuge-tracker/hb-refuge-tracker.php';
$fail = 0; function ok($name, $cond) { global $fail; echo ($cond ? 'PASS ' : 'FAIL ') . $name . "\n"; if (!$cond) { $fail++; } }
$real = json_decode(file_get_contents(__DIR__ . '/../data/dataset/tracker.json'), true);
ok('real dataset validates', hbrt_validate($real) === true);
ok('first store reports updated', hbrt_store($real) === 'updated');
ok('same dataset again reports unchanged', hbrt_store($real) === 'unchanged');
ok('stored file reads back with the same record count', hbrt_read()['records'] === $real['records']);
$bad = $real; unset($bad['rows']);
ok('dataset without rows is refused', is_wp_error(hbrt_store($bad)));
$bad = $real; $bad['schema'] = 1;
ok('wrong schema is refused', is_wp_error(hbrt_store($bad)));
$bad = $real; $first = array_key_first($bad['rows']); $bad['rows'][$first][0][2] = 'x';
ok('non-numeric cell is refused', is_wp_error(hbrt_store($bad)));
$small = $real; foreach ($small['rows'] as $s => $r) { $small['rows'][$s] = array_slice($r, 0, 10); } $small['records'] = 10 * count($small['rows']);
ok('dataset that shrank by more than 10 percent is refused', is_wp_error(hbrt_store($small)));
ok('refused uploads leave the stored data intact', hbrt_read()['records'] === $real['records']);
ok('forced upload of the small set is accepted', hbrt_store($small, true) === 'updated');
ok('previous copy kept as last known good', hbrt_read('tracker.prev.json')['records'] === $real['records']);
hbrt_set_status(array('last_check_result' => 'validation_failed', 'failed' => array('Week A'), 'latest_hunt_date' => '2026-11-22'));
hbrt_set_status(array('last_check_result' => 'validation_failed', 'failed' => array('Week A'), 'latest_hunt_date' => '2026-11-22'));
ok('one alert email for a repeated failure', count($GLOBALS['mail']) === 1);
hbrt_set_status(array('last_check_result' => 'no_change', 'latest_hunt_date' => '2026-11-22'));
hbrt_set_status(array('last_check_result' => 'source_unavailable', 'latest_hunt_date' => '2026-11-22'));
ok('a new failure after recovery alerts again', count($GLOBALS['mail']) === 2);
exit($fail ? 1 : 0);
