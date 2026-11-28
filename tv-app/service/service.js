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
 * Written for the TV's Node (old), so no newer JavaScript syntax.
 */
var pkgInfo = require('./package.json');
var Service = require('webos-service');
var service = new Service(pkgInfo.name);

var APP_ID = 'com.keith.tvdash';
var TICK_MS = 10 * 1000;           // clock check interval
var GAP_MS = 90 * 1000;            // a tick this late means we were asleep
var LAUNCH_DELAY_MS = 4000;        // let webOS restore the last app first
var MIN_BETWEEN_MS = 60 * 1000;    // never open twice for one wake-up

var started = false, keepAlive = null, powerSub = null;
var powerState = '', powerOk = null, powerError = '';
var lastTick = Date.now(), lastOpen = 0, opens = 0, log = [];

function note(text) {
  log.push(new Date().toISOString().slice(11, 19) + ' ' + text);
  if (log.length > 30) log.shift();
}

function openDashboard(why) {
  var now = Date.now();
  if (now - lastOpen < MIN_BETWEEN_MS) { note('skip ' + why + ' (just opened)'); return; }
  lastOpen = now;
  setTimeout(function () {
    service.call('luna://com.webos.applicationManager/launch', { id: APP_ID, params: { from: why } }, function (m) {
      var p = (m && m.payload) || {};
      if (p.returnValue === false) note('open failed (' + why + '): ' + (p.errorText || p.errorCode));
      else { opens++; note('opened (' + why + ')'); }
    });
  }, LAUNCH_DELAY_MS);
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
    // Back to plain "Active" from any other state = the TV came on.
    if (key === 'Active' && powerState && powerState !== 'Active') openDashboard('power on');
    powerState = key;
  });
  powerSub.on('cancel', function () { powerSub = null; note('power subscription ended'); });
}

function tick() {
  var now = Date.now(), gap = now - lastTick;
  lastTick = now;
  if (gap > GAP_MS) {
    note('woke after ' + Math.round(gap / 1000) + 's asleep');
    openDashboard('wake');
  }
}

function start() {
  if (started) return;
  started = true;
  service.activityManager.create('keepAlive', function (activity) { keepAlive = activity; note('keepAlive on'); });
  watchPower();
  lastTick = Date.now();
  setInterval(tick, TICK_MS);
  note('started');
}

service.register('start', function (message) {
  start();
  message.respond({ returnValue: true, started: started });
});

service.register('status', function (message) {
  message.respond({
    returnValue: true,
    started: started,
    keepAlive: !!keepAlive,
    powerState: powerState,
    powerOk: powerOk,
    powerError: powerError,
    opens: opens,
    log: log.slice(-12)
  });
});
