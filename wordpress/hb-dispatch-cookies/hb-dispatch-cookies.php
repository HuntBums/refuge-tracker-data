<?php
/**
 * Plugin Name: Hunt Bums Dispatch cookies
 * Description: Keeps the Dispatch popup's "already subscribed" and popup-test cookies for their full life. Safari deletes cookies set by page scripts after 7 days; cookies set by the site itself last.
 * Version: 1.0.0
 *
 * The popup calls POST /wp-json/huntbums/v1/dispatch-keep once per visit. This reads the
 * popup cookies the browser already holds and sets the same values again from the server.
 * It stores nothing and accepts no other input. It can also be pasted into WPCode as a PHP snippet.
 */

if (!defined('ABSPATH')) { exit; }

/** Cookie name => [allowed values, days to keep]. Matches the popup script. */
function hbdc_cookies() {
    return array(
        'hbpop_subscribed' => array(array('1'), 365),
        'hbpop_ab'         => array(array('a', 'b'), 90),
        'hbpop_ab2'        => array(array('b', 'c'), 90),
    );
}

/** Returns the cookies to set again: name => [value, days]. Anything unexpected is ignored. */
function hbdc_pick($sent) {
    $out = array();
    foreach (hbdc_cookies() as $name => $rule) {
        if (!isset($sent[$name]) || !is_string($sent[$name])) { continue; }
        if (in_array($sent[$name], $rule[0], true)) { $out[$name] = array($sent[$name], $rule[1]); }
    }
    return $out;
}

if (!function_exists('hbdc_send')) {
    function hbdc_send($name, $value, $options) { return setcookie($name, $value, $options); }
}

function hbdc_keep() {
    $kept = hbdc_pick($_COOKIE);
    foreach ($kept as $name => $v) {
        hbdc_send($name, $v[0], array(
            'expires'  => time() + $v[1] * DAY_IN_SECONDS,
            'path'     => '/',
            'secure'   => is_ssl(),
            'httponly' => false, /* the popup script reads these */
            'samesite' => 'Lax',
        ));
    }
    nocache_headers();
    return new WP_REST_Response(array('kept' => array_keys($kept)), 200);
}

add_action('rest_api_init', function () {
    register_rest_route('huntbums/v1', '/dispatch-keep', array(
        'methods'             => 'POST',
        'callback'            => 'hbdc_keep',
        'permission_callback' => '__return_true',
    ));
});
