<?php
require '/home/claude/wp/site/wp-load.php';
$mode = $argv[1];
if ($mode === 'live') { $i = hbrt_watchdog(); $w = get_option('hbrt_watch'); echo 'source: ', $w['source'], ' | issues: ', $i ? implode(' ', $i) : 'none', "\n"; }
if ($mode === 'missing') {
  // pretend the stored dataset and status do not know CDFW's newest weekly report
  $f = hbrt_file(); $d = json_decode(file_get_contents($f), true); $saved = $d;
  foreach ($d['src'] as $k => $v) { if ((string) $v === '249359') { unset($d['src'][$k]); } }
  file_put_contents($f, json_encode($d));
  $s = get_option('hbrt_status'); $s0 = $s; $s['source_docs'] = array_values(array_diff($s['source_docs'], array('249359'))); update_option('hbrt_status', $s);
  delete_option('hbrt_watch'); delete_transient('hbrt_watch_alert');
  $a = hbrt_watchdog(time()); echo 'first sighting: ', $a ? implode(' ', $a) : 'no issue yet', "\n";
  $b = hbrt_watchdog(time() + 2 * DAY_IN_SECONDS); echo 'two days later: ', $b ? implode(' ', $b) : 'none', "\n";
  file_put_contents($f, json_encode($saved)); update_option('hbrt_status', $s0); delete_option('hbrt_watch'); delete_transient('hbrt_watch_alert');
}
if ($mode === 'stale') {
  $s = get_option('hbrt_status'); $s0 = $s; $s['latest_hunt_date'] = '2026-11-01'; $s['last_source_check'] = '2026-11-25T00:00:00Z'; update_option('hbrt_status', $s);
  delete_transient('hbrt_watch_alert');
  $i = hbrt_watchdog(); echo implode("\n", $i), "\n";
  update_option('hbrt_status', $s0); delete_transient('hbrt_watch_alert');
}
