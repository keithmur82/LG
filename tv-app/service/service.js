/*
 * com.keith.tvdash.service: puts the TV on the streaming app the home mode names.
 *
 * Since 2.0.0 there's no dashboard on the TV (the wall panel has it; the TV's was too slow). This helper is what's
 * left: it checks the home mode every 2 seconds, and when the mode changes to Watch TV with an app (Sling, Hulu,
 * Netflix, Apple TV) it opens that app; Watch TV without one opens the TV's home screen to pick from. Every other
 * mode leaves the TV alone (put the TV in a HomeKit scene to turn it off for Night or Away).
 *
 * A change only counts if it happened in the last two minutes, so a mode set while the TV was off (and this
 * process asleep) doesn't jump to that app when the TV comes on later.
 *
 * It starts itself after a reboot with a persistent activity (see armBoot); the installer starts it after an
 * update, and opening the Mode Helper app starts it too. "status" reports what it has seen, and the app shows it.
 *
 * Written for the TV's Node (old), so no newer JavaScript syntax.
 */

var pkgInfo = require('./package.json');
var https = require('https');
var url = require('url');
var Service = require('webos-service');
var service = new Service(pkgInfo.name);

var APP_ID = 'com.keith.tvdash';

// Home mode (the same read-only row the dashboard watches)
var MODE_URL = 'https://vtmdwhtzdirlvwdllpot.supabase.co/rest/v1/current_mode?select=mode,app,changed_at&id=eq.1';
var MODE_KEY = 'sb_publishable_esNe-qHebaet2vhbyPBAyg_E_qHtSuE';
var MODE_POLL_MS = 2 * 1000;       // a mode change shows up within about 2 s
var modeBusy = false;
var FRESH_MS = 2 * 60 * 1000;       // a change older than this happened while the TV was off: ignore it
var HOME_ID = 'com.webos.app.home'; // the TV's own home screen, for Watch TV with no app named
var APP_IDS = {                     // app names set-mode stores -> webOS app ids
  sling: 'com.movenetworks.app.sling-tv-sling-production',
  hulu: 'hulu',
  netflix: 'netflix',
  appletv: 'com.apple.appletv'
};
function squash(s) { return String(s || '').toLowerCase().replace(/[^a-z0-9]/g, ''); }
var modeSeen = null, modeName = '', modeError = '';

var started = false, keepAlive = null;
var BOOT_ACTIVITY = 'com.keith.tvdash.service.boot';
var bootArm = '', opens = 0, lastOpened = '', log = [];

function note(text) {
  log.push(new Date().toISOString().slice(11, 19) + ' ' + text);
  if (log.length > 30) log.shift();
}

function launchApp(id, name) {
  service.call('luna://com.webos.applicationManager/launch', { id: id }, function (m) {
    var p = (m && m.payload) || {};
    if (p.returnValue === false) note('could not open ' + name + ': ' + (p.errorText || p.errorCode));
    else { opens++; lastOpened = name; note('opened ' + name); }
  });
}

function checkMode() {
  if (modeBusy) return;                          // the last check hasn't answered yet
  modeBusy = true;
  var opts = url.parse(MODE_URL);
  opts.headers = { apikey: MODE_KEY, Accept: 'application/json' };
  var req = https.get(opts, function (res) {
    var body = '';
    res.on('data', function (c) { body += c; });
    res.on('aborted', function () { modeBusy = false; });
    res.on('end', function () {
      modeBusy = false;
      var row;
      try { row = JSON.parse(body)[0]; } catch (e) { modeError = 'bad reply ' + res.statusCode; return; }
      if (!row) { modeError = 'no mode row'; return; }
      modeError = '';
      var stamp = Date.parse(String(row.changed_at || '').replace(' ', 'T').replace(/(\.\d{3})\d+/, '$1').replace(/([+-]\d\d)$/, '$1:00'))
                  || String(row.changed_at || '');
      var first = modeSeen === null, fresh = !first && stamp !== modeSeen;
      modeSeen = stamp;
      if (row.mode !== modeName) { modeName = row.mode; note('mode ' + modeName); }
      // Only a change that happens while we're watching counts; never the mode we found on start.
      if (!fresh) return;
      if (typeof stamp === 'number' && Date.now() - stamp > FRESH_MS) { note('skipped an old change (' + row.mode + ')'); return; }
      if (squash(row.mode) !== 'watchtv') return;   // only Watch TV moves the TV
      if (row.app && APP_IDS[row.app]) launchApp(APP_IDS[row.app], row.app);
      else launchApp(HOME_ID, 'the home screen');
    });
  });
  req.on('error', function (e) { modeBusy = false; modeError = e.message; });
  req.setTimeout(10000, function () { req.abort(); });
}

// Asks the activity manager to start this service by itself after a reboot. LG doesn't document which activities a
// developer app may create, so it tries two ways, best first, and keeps the first one the TV accepts:
//   boot   - call "start" when webOS signals core-boot-done (refused on Keith's TV);
//   every  - call "start" every 5 minutes, which also covers a reboot (start does nothing if already running).
// Persistent activities survive reboots; "replace" keeps a single copy however often this runs.
var BOOT_TRIGGER = {
  method: 'luna://com.webos.bootManager/getBootStatus',
  params: { subscribe: true },
  where: { prop: ['signals', 'core-boot-done'], op: '=', val: true }
};
var SELF_START = { method: 'luna://' + pkgInfo.name + '/start', params: {} };
var BOOT_WAYS = [
  { key: 'boot', type: { foreground: true, persist: true, continuous: true }, trigger: BOOT_TRIGGER, callback: SELF_START },
  { key: 'every', type: { background: true, persist: true }, schedule: { interval: '5m' }, callback: SELF_START }
];
var bootTried = [];

function armBoot(i) {
  i = i || 0;
  if (i >= BOOT_WAYS.length) { bootArm = 'refused (' + bootTried.join('; ') + ')'; note('boot start refused every way'); return; }
  var way = BOOT_WAYS[i], activity = { name: BOOT_ACTIVITY + '.' + way.key, description: 'Starts the Mode Helper after a reboot',
    type: way.type, callback: way.callback };
  if (way.trigger) activity.trigger = way.trigger;
  if (way.schedule) activity.schedule = way.schedule;
  service.call('luna://com.webos.service.activitymanager/create', { activity: activity, start: true, replace: true }, function (m) {
    var p = (m && m.payload) || {};
    if (p.returnValue === false) {
      bootTried.push(way.key + ': ' + (p.errorText || p.errorCode || '?'));
      armBoot(i + 1);
    } else {
      bootArm = way.key === 'boot' ? 'armed' : 'armed (' + way.key + ')';
      note('boot start ' + bootArm);
    }
  });
}

// An activity that called "start" has to be completed (and restarted) so it fires again next time.
function finishActivity(act) {
  if (!act || !act.activityId) return;
  service.call('luna://com.webos.service.activitymanager/complete', { activityId: act.activityId, restart: true }, function () {});
}

// 1.x could also open the dashboard at boot: take that activity away if it's there.
function dropOldLaunch() {
  service.call('luna://com.webos.service.activitymanager/cancel', { activityName: BOOT_ACTIVITY + '.launch' }, function () {});
}

function start() {
  if (started) return;
  started = true;
  armBoot();
  dropOldLaunch();
  service.activityManager.create('keepAlive', function (activity) { keepAlive = activity; note('keepAlive on'); });
  checkMode();
  setInterval(checkMode, MODE_POLL_MS);
  note('started');
}

service.register('start', function (message) {
  var p = (message && message.payload) || {};
  if (p.$activity && !started) note('started by the TV');
  if (p.$activity) finishActivity(p.$activity);
  start();
  message.respond({ returnValue: true, started: started });
});

service.register('status', function (message) {
  message.respond({
    returnValue: true,
    version: pkgInfo.version,
    started: started,
    keepAlive: !!keepAlive,
    bootArm: bootArm,
    opens: opens,
    lastOpened: lastOpened,
    mode: modeName,
    modeError: modeError,
    log: log.slice(-12)
  });
});
