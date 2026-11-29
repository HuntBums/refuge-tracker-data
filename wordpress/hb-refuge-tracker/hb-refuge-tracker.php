<?php
/**
 * Plugin Name: Hunt Bums Refuge Tracker Data
 * Description: Stores the verified CDFW hunt-results dataset for the California Refuge Hunt Results Tracker and serves it to the tracker page from this site. Data arrives from the scheduled ingestion job; nothing is fetched from visitors' browsers.
 * Version: 1.1.0
 * Author: Hunt Bums
 * License: GPL-2.0-or-later
 */

if (!defined('ABSPATH')) { exit; }

define('HBRT_NS', 'huntbums/v1');
define('HBRT_OPT', 'hbrt_status');
define('HBRT_SUMMARY', 'hbrt_summary');
define('HBRT_LOG', 'hbrt_log');
define('HBRT_WATCH', 'hbrt_watch');
define('HBRT_SOURCE', 'https://wildlife.ca.gov/Hunting/Waterfowl');
define('HBRT_STALE_DAYS', 12);

function hbrt_dir() {
    $u = wp_upload_dir();
    return trailingslashit($u['basedir']) . 'hb-refuge-tracker';
}
function hbrt_file($name = 'tracker.json') { return trailingslashit(hbrt_dir()) . $name; }

function hbrt_log($msg) {
    $log = get_option(HBRT_LOG, array());
    array_unshift($log, gmdate('Y-m-d H:i') . ' UTC  ' . $msg);
    update_option(HBRT_LOG, array_slice($log, 0, 40), false);
}

/** Basic shape and sanity checks. Returns true or a WP_Error. */
function hbrt_validate($d, $force = false) {
    if (!is_array($d) || empty($d['schema']) || (int) $d['schema'] !== 2) { return new WP_Error('hbrt_schema', 'Dataset schema is missing or not version 2.'); }
    foreach (array('seasons', 'areas', 'sp', 'rows') as $k) {
        if (empty($d[$k]) || !is_array($d[$k])) { return new WP_Error('hbrt_shape', 'Dataset is missing "' . $k . '".'); }
    }
    $n = 0;
    foreach ($d['rows'] as $season => $rows) {
        if (!is_array($rows)) { return new WP_Error('hbrt_shape', 'Rows for ' . $season . ' are not a list.'); }
        foreach ($rows as $r) {
            if (!is_array($r) || count($r) !== 7) { return new WP_Error('hbrt_row', 'A row in ' . $season . ' does not have 7 values.'); }
            foreach ($r as $v) { if (!is_int($v) || ($v < 0 && $v !== $r[1])) { return new WP_Error('hbrt_row', 'A row in ' . $season . ' has a non-numeric or negative value.'); } }
            $n++;
        }
    }
    if (isset($d['records']) && (int) $d['records'] !== $n) { return new WP_Error('hbrt_count', 'Record count does not match the rows sent.'); }
    $cur = hbrt_read();
    if (!$force && $cur && !empty($cur['records']) && $n < 0.9 * (int) $cur['records']) {
        return new WP_Error('hbrt_shrink', 'New dataset has ' . $n . ' records, far fewer than the ' . (int) $cur['records'] . ' stored. Refused. Use the manual upload with "force" if this is intended.');
    }
    return true;
}

function hbrt_read($name = 'tracker.json') {
    $f = hbrt_file($name);
    if (!file_exists($f)) { return null; }
    $d = json_decode(file_get_contents($f), true);
    return is_array($d) ? $d : null;
}

function hbrt_purge_caches() {
    if (function_exists('rocket_clean_domain')) { rocket_clean_domain(); }
    if (function_exists('w3tc_flush_all')) { w3tc_flush_all(); }
    if (function_exists('wp_cache_clear_cache')) { wp_cache_clear_cache(); }
    if (class_exists('LiteSpeed\Purge') || defined('LSCWP_V')) { do_action('litespeed_purge_all'); }
    if (function_exists('sg_cachepress_purge_cache')) { sg_cachepress_purge_cache(); }
    do_action('hbrt_dataset_updated');
}

/** Store a validated dataset, keeping the previous one as the last known good copy. */
function hbrt_store($d, $force = false) {
    $ok = hbrt_validate($d, $force);
    if (is_wp_error($ok)) { hbrt_log('REFUSED: ' . $ok->get_error_message()); return $ok; }
    if (!wp_mkdir_p(hbrt_dir())) { return new WP_Error('hbrt_fs', 'Could not create the data folder in uploads.'); }
    $json = wp_json_encode($d);
    $f = hbrt_file();
    if (file_exists($f) && md5_file($f) === md5($json)) { return 'unchanged'; }
    if (file_exists($f)) { @copy($f, hbrt_file('tracker.prev.json')); }
    $tmp = $f . '.tmp';
    if (file_put_contents($tmp, $json) === false || !@rename($tmp, $f)) { return new WP_Error('hbrt_fs', 'Could not write the dataset file.'); }
    hbrt_log('Dataset updated: ' . (int) $d['records'] . ' records, hunts through ' . sanitize_text_field($d['latest_hunt_date']));
    hbrt_purge_caches();
    return 'updated';
}

function hbrt_set_status($s) {
    if (!is_array($s)) { return; }
    $clean = array();
    foreach (array('last_source_check', 'last_check_result', 'last_data_update', 'latest_hunt_date', 'last_successful_check') as $k) { $clean[$k] = isset($s[$k]) ? sanitize_text_field($s[$k]) : null; }
    $clean['records'] = isset($s['records']) ? (int) $s['records'] : 0;
    $clean['consecutive_failures'] = isset($s['consecutive_failures']) ? (int) $s['consecutive_failures'] : 0;
    $clean['stale'] = !empty($s['stale']);
    $clean['source_docs'] = array();
    if (!empty($s['source_docs']) && is_array($s['source_docs'])) { foreach ($s['source_docs'] as $doc) { $clean['source_docs'][] = preg_replace('/\D/', '', (string) $doc); } }
    $clean['failed'] = array();
    if (!empty($s['failed']) && is_array($s['failed'])) { foreach ($s['failed'] as $f) { $clean['failed'][] = sanitize_text_field($f); } }
    $prev = get_option(HBRT_OPT, array());
    update_option(HBRT_OPT, $clean, false);
    $bad = !in_array($clean['last_check_result'], array('updated', 'no_change'), true);
    if ($bad) {
        $sig = md5($clean['last_check_result'] . implode('|', $clean['failed']));
        if (get_transient('hbrt_alert') !== $sig) {
            set_transient('hbrt_alert', $sig, DAY_IN_SECONDS);
            wp_mail(get_option('admin_email'), '[Hunt Bums] Refuge tracker update problem',
                "The scheduled CDFW check reported: " . $clean['last_check_result'] . "\n" .
                (empty($clean['failed']) ? '' : "Reports that failed: " . implode('; ', $clean['failed']) . "\n") .
                "The public tracker is still showing the last verified data (hunts through " . $clean['latest_hunt_date'] . ").\n" .
                admin_url('tools.php?page=hb-refuge-tracker'));
            hbrt_log('ALERT emailed: ' . $clean['last_check_result']);
        }
    } elseif (!empty($prev['last_check_result']) && !in_array($prev['last_check_result'], array('updated', 'no_change'), true)) {
        delete_transient('hbrt_alert');
        hbrt_log('Recovered: checks are passing again.');
    }
}

add_action('rest_api_init', function () {
    register_rest_route(HBRT_NS, '/refuge-tracker', array(
        array(
            'methods' => 'GET',
            'permission_callback' => '__return_true',
            'callback' => function () {
                $d = hbrt_read();
                if (!$d) { return new WP_Error('hbrt_empty', 'No dataset has been loaded yet.', array('status' => 404)); }
                $st = get_option(HBRT_OPT, array());
                unset($st['source_docs']);
                $d['status'] = $st;
                $r = new WP_REST_Response($d);
                $r->header('Cache-Control', 'public, max-age=300');
                return $r;
            },
        ),
        array(
            'methods' => 'POST',
            'permission_callback' => function () { return current_user_can('edit_posts'); },
            'callback' => function (WP_REST_Request $req) {
                $b = $req->get_json_params();
                $out = array('dataset' => 'not sent');
                if (!empty($b['dataset'])) {
                    $res = hbrt_store($b['dataset'], false);
                    if (is_wp_error($res)) { $res->add_data(array('status' => 422)); return $res; }
                    $out['dataset'] = $res;
                    if (isset($b['summary'])) { update_option(HBRT_SUMMARY, wp_kses_post($b['summary']), false); }
                }
                if (!empty($b['status'])) { hbrt_set_status($b['status']); $out['status'] = 'saved'; }
                return $out;
            },
        ),
    ));
});

/** [hb_refuge_tracker_summary] prints the latest verified week as plain HTML (works without JavaScript). */
add_shortcode('hb_refuge_tracker_summary', function () { return (string) get_option(HBRT_SUMMARY, ''); });
/* Keep the tracker page itself current: swap the snapshot built into the Code Module for the stored verified data and summary. */
add_filter('the_content', 'hbrt_fill_page', 99);
function hbrt_fill_page($html) {
    if (strpos($html, 'id="hb-tracker"') === false) { return $html; }
    $d = hbrt_read();
    if (!$d) { return $html; }
    $st = get_option(HBRT_OPT, array());
    unset($st['source_docs']);
    $d['status'] = $st;
    $json = str_replace('</', '<\/', wp_json_encode($d));
    $open = '<script type="application/json" id="tk-data">';
    $i = strpos($html, $open);
    if ($i !== false) {
        $j = strpos($html, '</script>', $i);
        if ($j !== false) { $html = substr($html, 0, $i + strlen($open)) . $json . substr($html, $j); }
    }
    $sum = (string) get_option(HBRT_SUMMARY, '');
    $a = strpos($html, '<!--hbrt-static-->');
    $b = strpos($html, '<!--/hbrt-static-->');
    if ($sum !== '' && $a !== false && $b !== false && $b > $a) {
        $html = substr($html, 0, $a + 18) . $sum . substr($html, $b);
    }
    return $html;
}
/* Structured data on the tracker page so search engines see the current coverage date. */
add_action('wp_head', function () {
    if (!is_singular()) { return; }
    $p = get_post();
    if (!$p || strpos($p->post_content, 'hb-tracker') === false) { return; }
    $d = hbrt_read();
    if (!$d) { return; }
    echo '<script type="application/ld+json">' . wp_json_encode(hbrt_jsonld($d)) . "</script>\n";
});
function hbrt_jsonld($d) {
    return array(
        '@context' => 'https://schema.org', '@type' => 'Dataset',
        'name' => 'California refuge waterfowl hunt results',
        'description' => 'Hunter visits, ducks and geese checked out at California public waterfowl hunting areas, by area and shoot day, from CDFW weekly hunt results.',
        'creator' => array('@type' => 'Organization', 'name' => 'Hunt Bums'),
        'isBasedOn' => HBRT_SOURCE,
        'temporalCoverage' => (isset($d['seasons'][0]) ? substr($d['seasons'][0], 0, 4) . '-10-01' : '') . '/' . sanitize_text_field($d['latest_hunt_date']),
        'spatialCoverage' => 'California',
        'dateModified' => sanitize_text_field($d['last_data_update']),
    );
}
/* Stand-in text for the tracker page's description, kept current with the data (used when no SEO plugin value is set). */
add_filter('hbrt_meta_description', function () {
    $s = get_option(HBRT_OPT, array());
    return empty($s['latest_hunt_date']) ? '' : 'Weekly CDFW refuge hunt results for every California public waterfowl area, through ' . date_i18n('F j, Y', strtotime($s['latest_hunt_date'])) . '.';
});

/** [hb_refuge_tracker_status] prints the latest hunt date included. */
add_shortcode('hb_refuge_tracker_status', function () {
    $s = get_option(HBRT_OPT, array());
    if (empty($s['latest_hunt_date'])) { return ''; }
    return esc_html('Hunt results through ' . date_i18n('F j, Y', strtotime($s['latest_hunt_date'])));
});

/* ---- Server-side watchdog: runs on this site twice a day, independent of the GitHub job ---- */
add_filter('cron_schedules', function ($s) { $s['hbrt_twice'] = array('interval' => 12 * HOUR_IN_SECONDS, 'display' => 'Twice daily (refuge tracker)'); return $s; });
register_activation_hook(__FILE__, function () { if (!wp_next_scheduled('hbrt_watchdog')) { wp_schedule_event(time() + 300, 'hbrt_twice', 'hbrt_watchdog'); } });
register_deactivation_hook(__FILE__, function () { wp_clear_scheduled_hook('hbrt_watchdog'); });
add_action('hbrt_watchdog', 'hbrt_watchdog');

function hbrt_in_season($t) { $m = (int) gmdate('n', $t); return $m >= 10 || $m <= 2; }

/** Checks the stored data's age, the GitHub job's last check, and whether CDFW lists a report the dataset does not have. */
function hbrt_watchdog($now = null) {
    $now = $now ? $now : time();
    $s = get_option(HBRT_OPT, array());
    $d = hbrt_read();
    $issues = array();
    if (!$d) { $issues[] = 'No dataset is stored on the site.'; }
    $season = hbrt_in_season($now);
    if ($season && !empty($s['last_source_check']) && $now - strtotime($s['last_source_check']) > 36 * HOUR_IN_SECONDS) {
        $issues[] = 'The scheduled CDFW check has not reported in since ' . $s['last_source_check'] . '. The GitHub job may be paused or failing.';
    }
    if ($season && !empty($s['latest_hunt_date']) && $now - strtotime($s['latest_hunt_date']) > HBRT_STALE_DAYS * DAY_IN_SECONDS) {
        $issues[] = 'The newest hunt date stored is ' . $s['latest_hunt_date'] . ', more than ' . HBRT_STALE_DAYS . ' days ago.';
    }
    $missing = array();
    $res = wp_remote_get(HBRT_SOURCE, array('timeout' => 20, 'user-agent' => 'HuntBumsRefugeTracker/1.1 (+' . home_url('/') . ')'));
    $watch = get_option(HBRT_WATCH, array());
    $watch['last_run'] = gmdate('c', $now);
    if (is_wp_error($res) || (int) wp_remote_retrieve_response_code($res) !== 200) {
        $watch['source'] = 'unreachable';
    } else {
        $watch['source'] = 'ok';
        $known = array();
        if ($d && !empty($d['src'])) { foreach ($d['src'] as $doc) { $known[(string) $doc] = 1; } }
        if (!empty($s['source_docs'])) { foreach ($s['source_docs'] as $doc) { $known[(string) $doc] = 1; } }
        if (preg_match_all('/DocumentID=(\d+)[^"\']*["\'][^>]*>\s*([^<]*Hunt Results[^<]*)</i', wp_remote_retrieve_body($res), $m, PREG_SET_ORDER)) {
            $first = isset($watch['first_seen']) ? $watch['first_seen'] : array();
            $min = ($d && !empty($d['seasons'][0])) ? (int) substr($d['seasons'][0], 0, 4) : 0;
            foreach ($m as $hit) {
                $doc = $hit[1];
                if (preg_match('/(\d{4})\s*-\s*\d{4}/', $hit[2], $yy) && (int) $yy[1] < $min) { continue; } // seasons the tracker does not cover
                if (isset($known[$doc])) { unset($first[$doc]); continue; }
                if (!isset($first[$doc])) { $first[$doc] = $now; }
                if ($now - $first[$doc] > DAY_IN_SECONDS) { $missing[] = trim(wp_strip_all_tags($hit[2])) . ' (DocumentID ' . $doc . ')'; }
            }
            $watch['first_seen'] = $first;
        }
    }
    if ($missing) { $issues[] = 'CDFW lists reports the tracker has not ingested for over a day: ' . implode('; ', $missing) . '.'; }
    $watch['issues'] = $issues;
    update_option(HBRT_WATCH, $watch, false);
    if ($missing && defined('HBRT_GITHUB_REPO') && defined('HBRT_GITHUB_TOKEN')) {
        wp_remote_post('https://api.github.com/repos/' . HBRT_GITHUB_REPO . '/dispatches', array('timeout' => 20, 'headers' => array('Authorization' => 'Bearer ' . HBRT_GITHUB_TOKEN, 'Accept' => 'application/vnd.github+json', 'User-Agent' => 'HuntBumsRefugeTracker'), 'body' => wp_json_encode(array('event_type' => 'cdfw-report-missing'))));
        hbrt_log('Watchdog asked GitHub to rerun the ingest job.');
    }
    if ($issues) {
        $sig = md5(implode('|', $issues));
        if (get_transient('hbrt_watch_alert') !== $sig) {
            set_transient('hbrt_watch_alert', $sig, 2 * DAY_IN_SECONDS);
            wp_mail(get_option('admin_email'), '[Hunt Bums] Refuge tracker needs attention', implode("\n", $issues) . "\n\nThe public tracker keeps showing the last verified data.\n" . admin_url('tools.php?page=hb-refuge-tracker'));
            hbrt_log('WATCHDOG: ' . implode(' ', $issues));
        }
    } else {
        delete_transient('hbrt_watch_alert');
    }
    return $issues;
}

/* ---- Tools > Refuge Tracker: status, log, manual recovery ---- */
add_action('admin_menu', function () {
    add_management_page('Refuge Tracker', 'Refuge Tracker', 'manage_options', 'hb-refuge-tracker', 'hbrt_admin_page');
});

function hbrt_admin_page() {
    if (!current_user_can('manage_options')) { return; }
    $msg = '';
    if (!empty($_POST['hbrt_action']) && check_admin_referer('hbrt_admin')) {
        if ($_POST['hbrt_action'] === 'restore') {
            $prev = hbrt_read('tracker.prev.json');
            $res = $prev ? hbrt_store($prev, true) : new WP_Error('hbrt_none', 'No previous dataset is stored.');
            $msg = is_wp_error($res) ? $res->get_error_message() : 'Previous dataset restored.';
        } elseif ($_POST['hbrt_action'] === 'watch') {
            $iss = hbrt_watchdog();
            $msg = $iss ? 'Watchdog found: ' . implode(' ', $iss) : 'Watchdog found no problems.';
        } elseif ($_POST['hbrt_action'] === 'upload' && !empty($_FILES['hbrt_json']['tmp_name'])) {
            $d = json_decode(file_get_contents($_FILES['hbrt_json']['tmp_name']), true);
            $res = hbrt_store($d, !empty($_POST['hbrt_force']));
            $msg = is_wp_error($res) ? $res->get_error_message() : 'Upload result: ' . $res . '.';
        }
    }
    $s = get_option(HBRT_OPT, array());
    $d = hbrt_read();
    echo '<div class="wrap"><h1>Refuge Tracker data</h1>';
    if ($msg) { echo '<div class="notice notice-info"><p>' . esc_html($msg) . '</p></div>'; }
    echo '<table class="widefat striped" style="max-width:640px"><tbody>';
    $rows = array(
        'Hunt results through' => isset($s['latest_hunt_date']) ? $s['latest_hunt_date'] : 'none',
        'Last successful data update' => isset($s['last_data_update']) ? $s['last_data_update'] : 'none',
        'Last CDFW check' => isset($s['last_source_check']) ? $s['last_source_check'] : 'none',
        'Last successful CDFW check' => isset($s['last_successful_check']) ? $s['last_successful_check'] : 'none',
        'Result of last check' => isset($s['last_check_result']) ? $s['last_check_result'] : 'none',
        'Failures in a row' => isset($s['consecutive_failures']) ? $s['consecutive_failures'] : 0,
        'Site watchdog last ran' => ($w = get_option(HBRT_WATCH, array())) && !empty($w['last_run']) ? $w['last_run'] . ' (CDFW page ' . $w['source'] . ')' : 'not yet',
        'Watchdog warnings' => !empty($w['issues']) ? implode(' ', $w['issues']) : 'none',
        'Next watchdog run' => wp_next_scheduled('hbrt_watchdog') ? gmdate('Y-m-d H:i', wp_next_scheduled('hbrt_watchdog')) . ' UTC' : 'not scheduled',
        'Records stored' => $d ? (int) $d['records'] : 0,
        'Reports that failed' => empty($s['failed']) ? 'none' : implode('; ', $s['failed']),
    );
    foreach ($rows as $k => $v) { echo '<tr><th>' . esc_html($k) . '</th><td>' . esc_html($v) . '</td></tr>'; }
    echo '</tbody></table>';
    echo '<h2>Manual recovery</h2><form method="post" enctype="multipart/form-data">';
    wp_nonce_field('hbrt_admin');
    echo '<p><input type="file" name="hbrt_json" accept="application/json"> <label><input type="checkbox" name="hbrt_force" value="1"> Force (skip the shrink check)</label> ';
    echo '<button class="button button-primary" name="hbrt_action" value="upload">Upload tracker.json</button></p>';
    echo '<p><button class="button" name="hbrt_action" value="restore">Restore the previous dataset</button> <button class="button" name="hbrt_action" value="watch">Run the watchdog now</button></p></form>';
    echo '<h2>Recent activity</h2><pre style="background:#fff;padding:12px;max-width:900px;overflow:auto">' . esc_html(implode("\n", get_option(HBRT_LOG, array()))) . '</pre></div>';
}
