/*
 * com.keith.tvdash.service: opens the Dashboard app when the TV turns on.
 *
 * LG has no setting or API for "open this app at power-on", so this is an
 * experiment. The Dashboard app starts it ("start") each time it opens, and it
 * then stays running with a keepAlive activity, watching for the TV waking up
 * in two independent ways:
 *
 *   1. the TV's power state (com.webos.service.tvpower), if this service is
 *      allowed to read it; a change back to "Active" means the TV came on;
 *   2. its own clock: with Quick Start+ the TV sleeps when it's "off", which
 *      freezes this process, so a tick that arrives far later than expected
 *      means the TV just woke up.
 *
 * Either one opens com.keith.tvdash a few seconds later (after webOS has put
 * back whatever was on screen). "status" reports what it has seen, and the
 * Dashboard app shows that in its Settings.
 *
 * Since 1.4.0 it also tries to start itself after the TV reboots, with a
 * persistent activity (see armBoot), so a power cut, an unplug or the TV
 * restarting no longer leaves it off until the Dashboard app is opened. If
 * the TV refuses every way, "status" says why (bootArm), and opening the
 * Dashboard app still starts it as before.
 *
 * It also checks the home mode every 2 seconds. When the mode changes, it
 * brings the dashboard to the front, even over Sling or Hulu, except for the
 * modes in STAY_MODES (Movie), which never interrupt. A Watch TV change that
 * names an app (Sling, Hulu, Netflix, Apple TV) opens that app instead.
 *
 * Written for the TV's Node (old), so no newer JavaScript syntax.
 */
var pkgInfo = require('./package.json');
var https = require('https');
var url = require('url');
var Service = require('webos-service');
var service = new Service(pkgInfo.name);

var APP_ID = 'com.keith.tvdash';
var TICK_MS = 10 * 1000;           // clock check interval
var GAP_MS = 90 * 1000;            // a tick this late means we were asleep
var LAUNCH_DELAY_MS = 4000;        // let webOS restore the last app first
var MIN_BETWEEN_MS = 60 * 1000;    // never open twice for one wake-up

// Home mode (the same read-only row the dashboard watches)
var MODE_URL = 'https://vtmdwhtzdirlvwdllpot.supabase.co/rest/v1/current_mode?select=mode,app,changed_at&id=eq.1';
var MODE_KEY = 'sb_publishable_esNe-qHebaet2vhbyPBAyg_E_qHtSuE';
var MODE_POLL_MS = 2 * 1000;       // a mode change shows up within about 2 s
var modeBusy = false;
var STAY_MODES = ['movie'];        // every other mode change brings the dashboard to the front
var APP_IDS = {                     // app names set-mode stores -> webOS app ids
  sling: 'com.movenetworks.app.sling-tv-sling-production',
  hulu: 'hulu',
  netflix: 'netflix',
  appletv: 'com.apple.appletv'
};
function squash(s) { return String(s || '').toLowerCase().replace(/[^a-z0-9]/g, ''); }
var modeSeen = null, modeName = '', modeError = '';

var started = false, keepAlive = null, powerSub = null;
var BOOT_ACTIVITY = 'com.keith.tvdash.service.boot';
var bootArm = '', bootStart = false, closeError = '';
var powerState = '', powerOk = null, powerError = '';
var lastTick = Date.now(), lastOpen = 0, opens = 0, log = [];

function note(text) {
  log.push(new Date().toISOString().slice(11, 19) + ' ' + text);
  if (log.length > 30) log.shift();
}

// delay: after a wake-up, give webOS a moment to put back the last app first; a mode change opens at once.
function openDashboard(why, delay) {
  var now = Date.now();
  if (now - lastOpen < MIN_BETWEEN_MS) { note('skip ' + why + ' (just opened)'); return; }
  lastOpen = now;
  setTimeout(function () {
    service.call('luna://com.webos.applicationManager/launch', { id: APP_ID, params: { from: why } }, function (m) {
      var p = (m && m.payload) || {};
      if (p.returnValue === false) note('open failed (' + why + '): ' + (p.errorText || p.errorCode));
      else { opens++; note('opened (' + why + ')'); }
    });
  }, delay === undefined ? LAUNCH_DELAY_MS : delay);
}

// Since 1.5.1: when a mode change brings the dashboard back, close the streaming apps a few seconds later. A
// suspended Sling kept enough of the TV's memory that the dashboard was killed and restarted every 30 seconds.
// Closing an app that isn't running just errors, which is ignored; any other refusal shows in status.
function closeStreaming() {
  Object.keys(APP_IDS).forEach(function (k) {
    service.call('luna://com.webos.applicationManager/closeByAppId', { id: APP_IDS[k] }, function (m) {
      var p = (m && m.payload) || {};
      if (p.returnValue !== false) { note('closed ' + k); return; }
      var why = String(p.errorText || p.errorCode || '');
      if (!/not running|isn.t running|no such|not found|-101|-102/i.test(why)) closeError = why;
    });
  });
}

function launchApp(id, name) {
  service.call('luna://com.webos.applicationManager/launch', { id: id }, function (m) {
    var p = (m && m.payload) || {};
    if (p.returnValue === false) note('could not open ' + name + ': ' + (p.errorText || p.errorCode));
    else note('opened ' + name);
  });
}

function watchPower() {
  powerSub = service.subscribe('luna://com.webos.service.tvpower/power/getPowerState', { subscribe: true });
  powerSub.on('response', function (m) {
    var p = (m && m.payload) || {};
    if (p.returnValue === false) {
      powerOk = false;
      powerError = p.errorText || String(p.errorCode || 'denied');
      note('power state unavailable: ' + powerError);
      return;
    }
    powerOk = true;
    var key = String(p.state || '') + (p.processing ? ' (' + p.processing + ')' : '');
    if (key !== powerState) note('power ' + key);
    // Started by the boot activity with the screen on (someone turned the TV on after a power cut): show the dashboard.
    if (bootStart && !powerState && key === 'Active') openDashboard('boot', 6000);
    // Back to plain "Active" from any other state = the TV came on.
    if (key === 'Active' && powerState && powerState !== 'Active') openDashboard('power on');
    powerState = key;
  });
  powerSub.on('cancel', function () { powerSub = null; note('power subscription ended'); });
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
      var stamp = Date.parse(String(row.changed_at || '').replace(' ', 'T')) || String(row.changed_at || '');
      var first = modeSeen === null, fresh = !first && stamp !== modeSeen;
      modeSeen = stamp;
      if (row.mode !== modeName) { modeName = row.mode; note('mode ' + modeName); }
      // Only a change that happens while we're watching counts; never the mode we found on start.
      if (!fresh) return;
      if (row.app && APP_IDS[row.app]) {
        launchApp(APP_IDS[row.app], row.app);
      } else if (STAY_MODES.indexOf(squash(row.mode)) < 0) {
        lastOpen = 0;                            // a mode change always gets its own open
        openDashboard('mode ' + row.mode, 0);
        if (squash(row.mode) !== 'watchtv') setTimeout(closeStreaming, 3000);
      }
    });
  });
  req.on('error', function (e) { modeBusy = false; modeError = e.message; });
  req.setTimeout(10000, function () { req.abort(); });
}

function tick() {
  var now = Date.now(), gap = now - lastTick;
  lastTick = now;
  if (gap > GAP_MS) {
    note('woke after ' + Math.round(gap / 1000) + 's asleep');
    openDashboard('wake');
  }
}

// Asks the activity manager to start this service by itself after a reboot. LG doesn't document which activities a
// developer app may create, so it tries three ways, best first, and keeps the first one the TV accepts:
//   boot   - call "start" when webOS signals core-boot-done (1.4.0 tried only this; refused on Keith's TV);
//   every  - call "start" every 5 minutes, which also covers a reboot (start does nothing if already running);
//   launch - open the Dashboard app at boot, which starts this service the way opening it by hand does.
// Persistent activities survive reboots; "replace" keeps a single copy however often this runs.
var BOOT_TRIGGER = {
  method: 'luna://com.webos.bootManager/getBootStatus',
  params: { subscribe: true },
  where: { prop: ['signals', 'core-boot-done'], op: '=', val: true }
};
var SELF_START = { method: 'luna://' + pkgInfo.name + '/start', params: {} };
var BOOT_WAYS = [
  { key: 'boot', type: { foreground: true, persist: true, continuous: true }, trigger: BOOT_TRIGGER, callback: SELF_START },
  { key: 'every', type: { background: true, persist: true }, schedule: { interval: '5m' }, callback: SELF_START },
  { key: 'launch', type: { foreground: true, persist: true, continuous: true }, trigger: BOOT_TRIGGER,
    callback: { method: 'luna://com.webos.applicationManager/launch', params: { id: APP_ID, params: { from: 'boot' } } } }
];
var bootTried = [];

function armBoot(i) {
  i = i || 0;
  if (i >= BOOT_WAYS.length) { bootArm = 'refused (' + bootTried.join('; ') + ')'; note('boot start refused every way'); return; }
  var way = BOOT_WAYS[i], activity = { name: BOOT_ACTIVITY + '.' + way.key, description: 'Starts the Dashboard helper after a reboot',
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

function start() {
  if (started) return;
  started = true;
  armBoot();
  service.activityManager.create('keepAlive', function (activity) { keepAlive = activity; note('keepAlive on'); });
  watchPower();
  lastTick = Date.now();
  setInterval(tick, TICK_MS);
  checkMode();
  setInterval(checkMode, MODE_POLL_MS);
  note('started');
}

service.register('start', function (message) {
  var p = (message && message.payload) || {};
  if (p.$activity && !started) { bootStart = true; note('started by the TV'); }
  if (p.$activity) finishActivity(p.$activity);
  start();
  message.respond({ returnValue: true, started: started });
});

service.register('status', function (message) {
  message.respond({
    returnValue: true,
    started: started,
    keepAlive: !!keepAlive,
    bootArm: bootArm,
    closeError: closeError,
    powerState: powerState,
    powerOk: powerOk,
    powerError: powerError,
    opens: opens,
    mode: modeName,
    modeError: modeError,
    log: log.slice(-12)
  });
});
