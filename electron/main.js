// Sales Buddy - Electron desktop shell.
//
// This is the "shell/supervisor" model (option 1): Electron does NOT replace the
// Flask app - it wraps the SAME git-pulled repo. On launch it starts the Python
// supervisor (which spawns the web + worker under SALESBUDDY_SUPERVISED), waits
// for the web server to come up, then loads it in a BrowserWindow. It lives in
// the tray so the background worker keeps running (morning jobs), and it still
// works in a real browser tab because it's just a local web server.
//
// Updates come via git-pull of the repo (same mechanism as the standalone web
// app), so a single `git pull` updates the app logic in both worlds. Electron
// itself only needs updating when this shell code changes.

const { app, BrowserWindow, Tray, Menu, shell, dialog, nativeTheme, screen } = require('electron');
const { statusScreenUrl: renderStatusScreen } = require('./status-screen');
const { TITLE_BAR_HEIGHT, attachShellTheme, readShellTheme } = require('./shell-theme');
const { menuSnapshot, attachShellMenu } = require('./shell-menu');
const { createWindowState } = require('./window-state');
const { createInputFocusDiagnostics } = require('./input-focus');
const { configureGit } = require('./git-runtime');
const { spawn, execFile, execFileSync } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const http = require('http');
const { randomUUID } = require('crypto');
const { MAX_STARTUP_MS, startupDecision, trustedStatusEvent, diagnosticReport,
  recoveryPoint, verifyRecoveryIntegrity,
  bundledShellMatchesSource: verifyBundledShellSource } = require('./upgrade-safety');

const APP_VERSION = require('./package.json').version;
const DEV_CLIENT = process.argv.includes('--dev-client');
if (DEV_CLIENT) {
  app.setPath('userData', path.join(app.getPath('appData'), 'SalesBuddy-dev-shell'));
}

// Where the git-pulled Flask app lives (venv, supervisor, static, .env). In dev
// we run `electron .` from inside the repo, so the repo is one level up from
// electron/. When packaged, the signed exe is dropped in a subfolder of the
// install dir (e.g. <install>\electron-dist\Sales Buddy.exe), so the repo is one
// level up from the exe's folder. SALESBUDDY_REPO overrides both if set.
const REPO_ROOT = process.env.SALESBUDDY_REPO
  ? process.env.SALESBUDDY_REPO
  : (app.isPackaged
    ? path.resolve(path.dirname(process.execPath), '..')
    : path.resolve(__dirname, '..'));
const IS_WIN = process.platform === 'win32';
const PYTHON = path.join(
  REPO_ROOT, 'venv', 'Scripts', IS_WIN ? 'python.exe' : 'python'
);
const ICON = path.join(REPO_ROOT, 'static', 'icon.ico');
const LOG_DIR = path.join(REPO_ROOT, 'logs');
const MAIN_LOG = path.join(LOG_DIR, 'electron-main.log');
const STACK_LOG = path.join(LOG_DIR, 'electron-stack.log');
// Sentinel the web app drops (from the Electron window OR a real browser tab)
// to ask the shell to run a git-pull update. Electron owns the update because
// it owns the supervisor process; letting server.ps1 tear the tree down would
// race with our own supervisor-restart handler.
const UPDATE_REQUEST_FILE = path.join(REPO_ROOT, 'data', 'electron-update.request');
// Sentinel the installer drops to ask us to quit cleanly before it restages the
// shell, so it can delete our exe without fighting a file lock (and the user
// doesn't have to manually Quit from the tray first). We watch it the same way
// as the update request. Shells that predate this just get force-killed by the
// installer instead - the DB snapshot/restore covers either path.
const SHUTDOWN_REQUEST_FILE = path.join(REPO_ROOT, 'data', 'shutdown.request');
// Sentinel the web app drops to ask the shell to rebuild itself from the current
// on-disk repo source (Danger Zone "Rebuild desktop app" button, and the
// auto-chain after a shell-touching update). Handled like the update request but
// runs the build/stage chain instead of a git pull.
const REBUILD_REQUEST_FILE = path.join(REPO_ROOT, 'data', 'electron-rebuild.request');
// Small JSON the backend mirrors shell-relevant preferences into, so the shell
// can read them synchronously at boot before the backend is up (currently just
// start_minimized).
const SHELL_PREFS_FILE = path.join(REPO_ROOT, 'data', 'shell-prefs.json');
// Scripts invoked for a self-rebuild: build.ps1 produces a fresh win-unpacked,
// migrate-to-electron.ps1 stages it into electron-dist and relaunches.
const BUILD_SCRIPT = path.join(REPO_ROOT, 'electron', 'build.ps1');
const MIGRATE_SCRIPT = path.join(REPO_ROOT, 'scripts', 'migrate-to-electron.ps1');
const PORT = DEV_CLIENT ? 5000 : readEnvPort();
const HEALTH_URL = `http://localhost:${PORT}/health`;
const BASE_URL = `http://localhost:${PORT}/`;
const RENDERING_PREFS_FILE = path.join(app.getPath('userData'), 'rendering-preferences.json');

let supervisorProc = null;
const windows = new Set();
let tray = null;
let isQuitting = false;
let isUpdating = false;
let isBooting = true;
let updateStatus = {};
let inputFocusDiagnostics = null;
let bootIdentity = {bootId: randomUUID(), commit: null, started: Date.now(), exited: false};
let startupFailure = null;
let statusActionBusy = false;
let automaticRecoveryStarted = false;
const STARTUP_STATE = path.join(REPO_ROOT, 'data', 'startup-state.json');
const UPGRADE_STATE = path.join(REPO_ROOT, 'data', 'upgrade-state.json');
const UPGRADE_SCRIPT = path.join(REPO_ROOT, 'scripts', 'upgrade.py');

function prepareGit() {
  const git = configureGit({env: process.env, execute: execFileSync,
    platform: process.platform, cwd: REPO_ROOT});
  if (git !== 'git') log('Git found in a standard install location; child process PATH repaired');
  return git;
}

function readDurable(file) {
  try {
    const text = fs.readFileSync(file, 'utf8');
    return text.length <= 262144 ? JSON.parse(text) : null;
  } catch (_) { return null; }
}

function coordinator(action, args = []) {
  return runStep(PYTHON, [UPGRADE_SCRIPT, '--repo', REPO_ROOT, action, ...args], REPO_ROOT);
}

function showFailure(reason = 'startup') {
  if (automaticRecoveryStarted && !startupFailure) return;
  startupFailure = reason;
  log(`Startup stopped (reason=${reason})`);
  isBooting = true;
  isUpdating = false;
  const pending = readDurable(UPGRADE_STATE);
  if (!DEV_CLIENT && !automaticRecoveryStarted && pending?.recovery_ready &&
      pending.changes_started && pending.phase !== 'ready' &&
      !(pending.phase === 'restored' && !pending.notification_pending)) {
    automaticRecoveryStarted = true;
    startupFailure = null;
    showUpdatingScreen('Restoring your previous version',
      'The update failed. We are restoring your saved application and database. ' +
      'Please wait; no action is needed. This window will close while recovery finishes.');
    handoffRecovery().then(result => {
      if (!result.ok) {
        startupFailure = reason;
        log(`Automatic recovery handoff stopped: ${result.message}`);
        showUpdatingScreen('Automatic recovery needs attention', result.message);
      }
    }).catch(error => {
      startupFailure = reason;
      log(`Automatic recovery handoff failed: ${error.message}`);
      showUpdatingScreen('Automatic recovery needs attention',
        'Recovery could not start. Save a failure report. The workspace remains blocked.');
    });
    return;
  }
  const descriptions = {
    'git-missing': 'Git could not be found on PATH or in standard install locations. ' +
      'Install Git for Windows, then retry startup. Your database has not been opened.',
    revision: 'Git could not read the installed application version. ' +
      'Open Help > Open Logs Folder for details, or save a failure report.',
    runtime: 'The application Python environment is missing. ' +
      'Save a failure report and contact the maintainer.',
  };
  showUpdatingScreen('Sales Buddy needs attention', descriptions[reason] ||
    'The workspace could not start. Open Help > Open Logs Folder for details, ' +
    'or save a failure report.');
}

function openReadyWorkspace() {
  if (automaticRecoveryStarted) return;
  isBooting = false;
  startupFailure = null;
  reloadAllWindows();
  if (!shouldBootHidden() || pendingShowRequest) ensureWindow();
}

function acceptReadyWorkspace() {
  if (automaticRecoveryStarted) return;
  const pending = readDurable(UPGRADE_STATE);
  if (!DEV_CLIENT && pending && pending.phase !== 'ready' && pending.phase !== 'restored') {
    coordinator('accept', ['--boot-id', bootIdentity.bootId, '--port', String(PORT)])
      .then(openReadyWorkspace).catch(() => showFailure('accept'));
  } else {
    openReadyWorkspace();
  }
}

function bundledShellMatchesSource() {
  if (!app.isPackaged) return true;
  try {
    const matches = verifyBundledShellSource(fs, __dirname, REPO_ROOT);
    if (!matches) log('Packaged desktop source does not match installed source; startup blocked');
    return matches;
  } catch (error) {
    log(`Packaged desktop source verification could not run (${error.code || error.name})`);
    return false;
  }
}

async function retryStartup() {
  if (DEV_CLIENT) return;
  automaticRecoveryStarted = false;
  const failedOperation = startupFailure;
  isUpdating = true;
  isBooting = true;
  startupFailure = null;
  showUpdatingScreen('Starting Sales Buddy', 'Retrying the pending operation.');
  try {
    if (!stopStack()) throw new Error('Backend teardown did not complete');
    const pending = readDurable(UPGRADE_STATE);
    if (!pending && ['update', 'retry'].includes(failedOperation)) {
      await runStep('git', ['fetch', 'origin', 'main'], REPO_ROOT);
      await coordinator('prepare', ['--target', 'origin/main']);
      await coordinator('apply');
    }
    if (pending && !['ready', 'restored'].includes(pending.phase)) {
      if (!pending.recovery_ready) {
        // prepare owns resumption of an incomplete snapshot; never replace a complete one.
        await runStep('git', ['fetch', 'origin', 'main'], REPO_ROOT);
        await coordinator('prepare', ['--target', 'origin/main',
          ...(pending.needs_shell_rebuild ? ['--shell-rebuild'] : [])]);
      }
      if (pending.phase !== 'starting') await coordinator('apply');
      if (pending.needs_shell_rebuild &&
          (pending.failed_phase === 'shell' || !bundledShellMatchesSource())) {
        await runRebuild('retry');
        return;
      }
    }
    isUpdating = false;
    startStack();
    waitForServer(acceptReadyWorkspace);
  } catch (_) { showFailure('retry'); }
}

async function handoffRecovery() {
  const state = readDurable(UPGRADE_STATE);
  let frozen = recoveryPoint(fs, REPO_ROOT, state);
  if (!frozen) return {ok: false, message: 'A verified recovery point is unavailable.'};
  if (!verifyRecoveryIntegrity(fs, frozen, state)) {
    return {ok: false,
      message: 'Recovery integrity verification failed. Nothing was launched or restored.'};
  }
  try {
    await runStep(frozen.python, [frozen.runner, '--repo', REPO_ROOT, 'verify'], frozen.point);
  } catch (_) {
    return {ok: false,
      message: 'The saved recovery point could not pass verification. Nothing was launched or restored.'};
  }
  const confirmedState = readDurable(UPGRADE_STATE);
  if (!confirmedState || confirmedState.attempt_id !== state.attempt_id ||
      confirmedState.previous_commit !== state.previous_commit ||
      confirmedState.database !== state.database ||
      confirmedState.runner_sha256 !== state.runner_sha256 ||
      confirmedState.backup_helper_sha256 !== state.backup_helper_sha256) {
    return {ok: false, message: 'The recovery point changed. Nothing was launched or restored.'};
  }
  frozen = recoveryPoint(fs, REPO_ROOT, confirmedState);
  if (!frozen) return {ok: false, message: 'The recovery point is no longer available.'};
  if (!verifyRecoveryIntegrity(fs, frozen, confirmedState)) {
    return {ok: false,
      message: 'Recovery integrity verification failed. Nothing was launched or restored.'};
  }
  try {
    await runStep(frozen.python, [frozen.runner, '--repo', REPO_ROOT, 'verify'], frozen.point);
  } catch (_) {
    return {ok: false,
      message: 'The saved recovery point could not pass verification. Nothing was launched or restored.'};
  }
  if (!IS_WIN) return {ok: false, message: 'Recovery handoff requires Windows.'};
  if (!stopStack()) return {ok: false, message: 'Backend teardown failed. Nothing was restored.'};
  // Reject cmd expansion characters rather than interpolating untrusted paths into a helper.
  if ([frozen.python, frozen.runner, frozen.point, REPO_ROOT]
    .some(value => /["%!\r\n&|<>^]/.test(value))) {
    return {ok: false, message: 'The recovery location cannot be launched safely.'};
  }
  const helper = path.join(frozen.point, 'launch-recovery.cmd');
  fs.writeFileSync(helper, '@echo off\r\nchcp 65001 >nul\r\n' +
    `"${frozen.python}" "${frozen.runner}" --repo "${REPO_ROOT}" recover ` +
    `--parent-pid ${process.pid}\r\n` +
    'if %errorlevel% equ 2 exit /b 0\r\n' +
    'if errorlevel 1 (\r\necho Recovery did not finish. Saved files have been retained.\r\npause\r\n)\r\n',
    'utf8');
  await new Promise((resolve, reject) => {
    const launcher = spawn('cmd.exe', ['/d', '/c', 'start', '', '/min', 'cmd.exe', '/d', '/c', helper],
      {cwd: frozen.point, stdio: 'ignore', windowsHide: true});
    const timer = setTimeout(() => reject(new Error('Recovery handoff timed out')), 10000);
    launcher.on('error', error => { clearTimeout(timer); reject(error); });
    launcher.on('exit', code => {
      clearTimeout(timer);
      if (code !== 0) reject(new Error('Recovery handoff failed'));
      else resolve();
    });
  });
  isQuitting = true;
  exitShell();
  return {ok: true, message: 'Recovery was handed off for verification, not yet completed.'};
}

async function statusAction(action) {
  if (statusActionBusy) return {ok: false, message: 'An action is already in progress.'};
  statusActionBusy = true;
  try {
    if (action === 'export') {
      const {canceled, filePath} = await dialog.showSaveDialog({
        title: 'Save private failure report', defaultPath: 'salesbuddy-failure.json',
        filters: [{name: 'JSON report', extensions: ['json']}],
      });
      if (canceled || !filePath) return {ok: false, message: 'Report save canceled.'};
      const report = diagnosticReport(readDurable(STARTUP_STATE), readDurable(UPGRADE_STATE),
        APP_VERSION, process.platform, startupFailure);
      fs.writeFileSync(filePath, JSON.stringify(report, null, 2), 'utf8');
      return {ok: true, message: 'Private failure report saved.'};
    }
    if (action === 'recover') return await handoffRecovery();
    if (action === 'retry') {
      await retryStartup();
      return {ok: !startupFailure, message: startupFailure ? 'Retry failed. Save a failure report.'
        : 'Readiness verification is in progress.'};
    }
    return {ok: false, message: 'Action unavailable.'};
  } catch (_) {
    return {ok: false, message: 'The action could not finish. The workspace remains blocked.'};
  } finally { statusActionBusy = false; }
}

// Launch flags. --startup = an automatic launch (login autostart / installer
// warm-up): honor the start-minimized preference. --minimized = force hidden
// regardless of the pref (installer warm-up, so it stays hidden until the user
// clicks Finish). No flag = an explicit user launch (shortcut / pin) -> always
// show the window.
const ARG_STARTUP = process.argv.includes('--startup');
const ARG_MINIMIZED = process.argv.includes('--minimized');
// A show requested during boot (tray click, second-instance, or the installer's
// Finish launch) is remembered and honored once the server is ready.
let pendingShowRequest = false;

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

let consoleOutputAvailable = true;
function handleConsoleError(error) {
  if (error.code !== 'EPIPE') throw error;
  consoleOutputAvailable = false;
  log('Electron console pipe closed (EPIPE); file logging remains available.');
}
process.stdout.on('error', handleConsoleError);

function log(msg) {
  const line = `${new Date().toISOString()} ${msg}\n`;
  try {
    fs.mkdirSync(LOG_DIR, { recursive: true });
    fs.appendFileSync(MAIN_LOG, line);
  } catch (_) { /* ignore */ }
  if (consoleOutputAvailable) {
    try {
      process.stdout.write(line);
    } catch (error) {
      handleConsoleError(error);
    }
  }
}

function readGpuRenderingPref() {
  try {
    const value = JSON.parse(fs.readFileSync(RENDERING_PREFS_FILE, 'utf8'));
    if (typeof value?.use_gpu_rendering !== 'boolean') {
      throw new Error('use_gpu_rendering must be a boolean');
    }
    return value.use_gpu_rendering;
  } catch (error) {
    if (error.code !== 'ENOENT') {
      log(`Could not read rendering preference; using GPU rendering: ${error.message}`);
    }
    return true;
  }
}

const windowState = createWindowState({
  file: path.join(app.getPath('userData'), 'window-state', 'state.json'),
  fs, screen, log, schedule: setTimeout, cancel: clearTimeout,
});

function exitShell() {
  inputFocusDiagnostics?.shutdown();
  windowState.shutdown();
  app.exit(0);
}

const GPU_RENDERING_AT_STARTUP = readGpuRenderingPref();
let useGpuRendering = GPU_RENDERING_AT_STARTUP;
if (!GPU_RENDERING_AT_STARTUP) app.disableHardwareAcceleration();

async function changeGpuRendering(item) {
  const enabled = item.checked;
  const temporary = `${RENDERING_PREFS_FILE}.tmp`;
  try {
    fs.mkdirSync(path.dirname(RENDERING_PREFS_FILE), {recursive: true});
    fs.writeFileSync(temporary, JSON.stringify({use_gpu_rendering: enabled}), 'utf8');
    fs.renameSync(temporary, RENDERING_PREFS_FILE);
  } catch (error) {
    item.checked = useGpuRendering;
    log(`Could not save rendering preference: ${error.message}`);
    dialog.showErrorBox('Could not save rendering preference',
      'Your rendering setting has not changed. Check Help > Open Logs Folder for details.');
    return;
  }
  useGpuRendering = enabled;
  buildAppMenu();
  if (enabled === GPU_RENDERING_AT_STARTUP) return;
  try {
    const {response} = await dialog.showMessageBox({
      type: 'question',
      buttons: ['Restart Now', 'Later'],
      defaultId: 1,
      cancelId: 1,
      title: 'Rendering preference saved',
      message: `Restart Sales Buddy to use ${enabled ? 'GPU' : 'software'} rendering.`,
      detail: 'Save any unfinished work before restarting. Choosing Later keeps the current '
        + 'rendering mode until you fully quit and reopen Sales Buddy.',
    });
    if (response === 0 && !isUpdating && !isQuitting) {
      relaunchVisible();
      app.quit();
    }
  } catch (error) {
    log(`Could not restart after changing rendering preference: ${error.message}`);
    dialog.showErrorBox('Rendering preference saved',
      'Please fully quit and reopen Sales Buddy to apply it.');
  }
}

function readEnvPort() {
  try {
    const txt = fs.readFileSync(path.join(REPO_ROOT, '.env'), 'utf8');
    const m = txt.match(/^\s*PORT\s*=\s*(\d+)/m);
    if (m) return parseInt(m[1], 10);
  } catch (_) { /* ignore */ }
  return 5151;
}

function readFlaskEnv() {
  try {
    const txt = fs.readFileSync(path.join(REPO_ROOT, '.env'), 'utf8');
    const m = txt.match(/^\s*FLASK_ENV\s*=\s*(.+?)\s*$/m);
    if (m) return m[1].trim().replace(/^['"]|['"]$/g, '').toLowerCase();
  } catch (_) { /* ignore */ }
  return 'production';
}

// Read the start-minimized preference the backend mirrors into shell-prefs.json.
// Synchronous + defensive so it works at boot before the backend is up.
function readStartMinimizedPref() {
  try {
    const obj = JSON.parse(fs.readFileSync(SHELL_PREFS_FILE, 'utf8'));
    return !!(obj && obj.start_minimized);
  } catch (_) { return false; }
}

// Whether this launch should boot straight to the tray (no window) once ready.
function shouldBootHidden() {
  if (ARG_MINIMIZED) return true;                            // warm-up: always hidden
  if (ARG_STARTUP && readStartMinimizedPref()) return true;  // login + pref on
  return false;                                              // explicit launch / off
}

// Updates are user-initiated, so their restart must restore the window even if
// this shell originally started at login. Electron otherwise preserves the
// original --startup/--minimized args and boots the replacement into the tray.
function relaunchVisible() {
  windowState.flush();
  const args = process.argv.slice(1).filter(
    (arg) => arg !== '--startup' && arg !== '--minimized'
  );
  app.relaunch({ args });
}

// Build the environment for the spawned stack. Mirrors scripts/supervisor.ps1:
// point the Azure CLI at the app's isolated per-environment config dir so MSX
// token acquisition uses the same file-based cache as the web/server, and pass
// the port through. Respects an already-set AZURE_CONFIG_DIR.
function buildStackEnv() {
  // SALESBUDDY_ELECTRON tells the backend it's running under the shell, so the
  // admin Update button delegates to Electron (sentinel file) instead of
  // spawning server.ps1 and fighting our supervisor.
  const env = { ...process.env, PORT: String(PORT), SALESBUDDY_ELECTRON: '1',
    SALESBUDDY_BOOT_ID: bootIdentity.bootId };
  if (!env.AZURE_CONFIG_DIR) {
    const profileFolder =
      readFlaskEnv() === 'development' ? 'SalesBuddyDev' : 'SalesBuddy';
    const home = path.join(os.homedir(), profileFolder);
    env.SALESBUDDY_HOME = home;
    env.AZURE_CONFIG_DIR = path.join(home, '.azure');
  }
  return env;
}

// ---------------------------------------------------------------------------
// Backend stack (Python supervisor -> web + worker)
// ---------------------------------------------------------------------------

function startStack() {
  if (DEV_CLIENT) return;
  bootIdentity = {bootId: randomUUID(), commit: null, started: Date.now(), exited: false};
  startupFailure = null;
  try {
    bootIdentity.commit = execFileSync(prepareGit(), ['rev-parse', 'HEAD'],
      {cwd: REPO_ROOT, windowsHide: true, timeout: 10000}).toString().trim();
    if (!/^[0-9a-f]{40,64}$/.test(bootIdentity.commit)) throw new Error('Invalid revision');
  } catch (error) {
    log(`Git startup check failed (code=${error.code || error.status || 'invalid-revision'})`);
    showFailure(error.code === 'GIT_NOT_FOUND' ? 'git-missing' : 'revision');
    return;
  }
  if (!fs.existsSync(PYTHON)) {
    log(`ERROR: python not found at ${PYTHON}`);
    showFailure('runtime');
    return;
  }

  fs.mkdirSync(LOG_DIR, { recursive: true });
  const out = fs.openSync(STACK_LOG, 'a');

  log(`Starting supervisor: ${PYTHON} -m app.supervisor (PORT=${PORT})`);
  const child = spawn(PYTHON, ['-m', 'app.supervisor'], {
    cwd: REPO_ROOT,
    env: buildStackEnv(),
    // Write stdout/stderr to a file (not a pipe) so nothing can deadlock on a
    // full, unread pipe buffer.
    stdio: ['ignore', out, out],
    windowsHide: true,
  });
  supervisorProc = child;
  child.on('error', () => {
    if (supervisorProc !== child) return;
    bootIdentity.exited = true;
    if (!isQuitting && !isUpdating) showFailure('supervisor');
  });
  child.on('exit', (code, signal) => {
    if (supervisorProc !== child) return;
    log(`Supervisor exited (code=${code} signal=${signal})`);
    supervisorProc = null;
    if (!isQuitting && !isUpdating) {
      bootIdentity.exited = true;
      showFailure('supervisor');
    }
  });
}

// Block the calling thread for `ms` milliseconds. Used between teardown sweeps
// so killed handles have a beat to release before we recheck the port. Node has
// no synchronous sleep, so we park on an Atomics.wait against a throwaway buffer.
function sleepSync(ms) {
  try { Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms); }
  catch (_) { /* SharedArrayBuffer unavailable - skip the pause */ }
}

// True when nothing is LISTENING on `port`. We ask Windows directly (rather than
// trying an async bind) so this stays synchronous inside teardown. On any error
// we conservatively report "busy" so callers keep trying rather than racing a
// squatter for the port.
function portIsFree(port) {
  if (!IS_WIN) return true;
  try {
    const out = execFileSync('powershell',
      ['-NoProfile', '-NonInteractive', '-Command',
        `if (Get-NetTCPConnection -LocalPort ${port} -State Listen ` +
        `-ErrorAction SilentlyContinue) { 'BUSY' } else { 'FREE' }`],
      { windowsHide: true, timeout: 10000 }).toString();
    return out.includes('FREE');
  } catch (_) {
    return false; // uncertain -> treat as busy
  }
}

// Kill every backend process rooted in THIS install (python/waitress shims plus
// any wedged WorkIQ node child) and wait for `port` to actually free up. We run
// a bounded number of passes rather than trusting a single kill, because a
// wedged process (e.g. a stuck WorkIQ subprocess) can take a moment to die.
// Returns true once the port is free, false if it never freed.
function sweepInstallBackendUntilPortFree(port, passes) {
  const root = REPO_ROOT.replace(/'/g, "''");
  const ps =
    "Get-CimInstance Win32_Process -Filter \"Name='python.exe' OR " +
    "Name='pythonw.exe' OR Name='waitress-serve.exe' OR Name='node.exe'\" | " +
    "Where-Object { $_.CommandLine -like '*" + root + "*' } | ForEach-Object { " +
    "taskkill /PID $_.ProcessId /T /F 2>$null }";
  for (let i = 0; i < passes; i++) {
    try {
      execFileSync('powershell',
        ['-NoProfile', '-NonInteractive', '-Command', ps],
        { windowsHide: true, stdio: 'ignore', timeout: 15000 });
    } catch (_) { /* best effort */ }
    if (portIsFree(port)) return true;
    sleepSync(500); // let handles release before the next pass
  }
  return portIsFree(port);
}

function stopStack() {
  const pid = supervisorProc ? supervisorProc.pid : null;
  supervisorProc = null;
  if (!IS_WIN) {
    if (pid) { try { process.kill(-pid, 'SIGTERM'); } catch (_) {} }
    return true;
  }
  // Windows teardown MUST be synchronous and belt-and-suspenders. Two reasons:
  //   1. before-quit does not await async work, so a fire-and-forget taskkill
  //      gets abandoned when Electron exits - leaving the backend alive. Use the
  //      *Sync* variants so quit actually waits for the kills to finish.
  //   2. The venv launcher shims (python.exe / waitress-serve.exe) spawn the REAL
  //      interpreter as a grandchild and then exit, breaking the parent-PID chain.
  //      So `taskkill /T` from the supervisor pid MISSES those orphans. That is
  //      exactly why a tray Quit left waitress + workers running on port 5151,
  //      whose stale WAL then corrupted a later DB restore. So we ALSO sweep any
  //      backend process whose command line lives under THIS install dir.
  if (pid) {
    log(`Stopping supervisor tree (pid ${pid})`);
    try {
      // NOTE: a timeout is essential. Without it, a taskkill that blocks on a
      // process wedged in the kernel would hang stopStack forever, which in turn
      // would keep runUpdate from ever reaching app.exit() - so the old shell
      // lingers holding the single-instance lock and the relaunched shell can
      // never take over. That is the exact shape of the prod update outage.
      execFileSync('taskkill', ['/pid', String(pid), '/T', '/F'],
        { windowsHide: true, stdio: 'ignore', timeout: 20000 });
    } catch (_) { /* already gone, or timed out - the sweep below is the backstop */ }
  }
  // Bounded-retry scoped sweep: kill any backend whose command line references
  // this install dir (catching shim-orphaned grandchildren and wedged WorkIQ node
  // children taskkill /T can't see), retrying until port PORT is actually free.
  const freed = sweepInstallBackendUntilPortFree(PORT, 6);
  if (!freed) {
    log(`ERROR: port ${PORT} still busy after teardown sweeps`);
  }
  log('Stack stopped');
  return freed;
}

function waitForServer(onReady, onSlow = () => {}, onFailure = showFailure) {
  const deadline = Date.now() + 60000;
  const started = Date.now();
  const identity = {...bootIdentity, recoveryStarted: isBooting ? bootIdentity.started : started};
  let stopped = false;
  let slow = false;
  let timer = null;
  let request = null;
  let lastError = null;
  const cancel = () => {
    stopped = true;
    clearTimeout(timer);
    if (request) request.destroy();
  };
  const retry = () => {
    if (stopped) return;
    if (isQuitting || isUpdating || automaticRecoveryStarted) return cancel();
    const decision = DEV_CLIENT ? (Date.now() - started >= MAX_STARTUP_MS ? 'deadline' : 'wait')
      : startupDecision(readDurable(STARTUP_STATE), null, identity, Date.now());
    if (startupFailure || ['failed', 'deadline', 'exited'].includes(decision)) {
      cancel();
      onFailure(startupFailure || decision);
      return;
    }
    if (!slow && Date.now() >= deadline) {
      slow = true;
      log('Backend startup is taking longer than 60s; continuing readiness checks');
      onSlow();
    }
    timer = setTimeout(attempt, slow ? 2000 : 500);
  };
  const attempt = () => {
    if (stopped) return;
    if (isQuitting || isUpdating || automaticRecoveryStarted) return cancel();
    const decision = DEV_CLIENT ? (Date.now() - started >= MAX_STARTUP_MS ? 'deadline' : 'wait')
      : startupDecision(readDurable(STARTUP_STATE), null, identity, Date.now());
    if (startupFailure || ['failed', 'deadline', 'exited'].includes(decision)) {
      cancel();
      onFailure(startupFailure || decision);
      return;
    }
    let settled = false;
    const complete = (ready) => {
      if (settled || stopped) return;
      if (automaticRecoveryStarted) return cancel();
      settled = true;
      if (!ready) return retry();
      cancel();
      onReady();
    };
    const req = http.get(HEALTH_URL, (res) => {
      let body = '';
      res.on('data', chunk => {
        body += chunk;
        if (body.length > 65536) { complete(false); req.destroy(); }
      });
      res.on('error', () => complete(false));
      res.on('end', () => {
        let health;
        try { health = JSON.parse(body); } catch (_) { return complete(false); }
        complete(res.statusCode === 200 && (DEV_CLIENT
          ? health.status === 'healthy' && health.database === 'connected'
          : startupDecision(readDurable(STARTUP_STATE), health, identity, Date.now()) === 'ready'));
      });
    });
    request = req;
    req.on('error', (error) => {
      if (!stopped && error.message !== lastError) {
        log(`Backend readiness request failed: ${error.message}`);
        lastError = error.message;
      }
      complete(false);
    });
    req.setTimeout(3000, () => {
      complete(false);
      req.destroy();
    });
  };
  attempt();
  return cancel;
}

// ---------------------------------------------------------------------------
// Updates (Electron-managed git pull)
// ---------------------------------------------------------------------------

// Run one external command to completion, logging its output. Rejects on a
// non-zero exit so the update chain can stop and roll back.
function runStep(file, args, cwd) {
  return new Promise((resolve, reject) => {
    if (file === 'git') file = prepareGit();
    log(`> ${file} ${args.join(' ')}`);
    execFile(
      file, args,
      { cwd, windowsHide: true, timeout: 20 * 60 * 1000, killSignal: 'SIGKILL',
        maxBuffer: 16 * 1024 * 1024 },
      (err, stdout, stderr) => {
        if (stdout && stdout.trim()) log(stdout.trim());
        if (stderr && stderr.trim()) log(stderr.trim());
        if (err) {
          const failure = new Error(err.killed ? 'Operation timed out' : 'Operation failed');
          failure.code = Number.isInteger(err.code) ? err.code : null;
          return reject(failure);
        }
        resolve((stdout || '').trim());
      }
    );
  });
}

// Replace the window contents with a lightweight splash so the user isn't
// staring at a dead backend while we pull/reinstall or rebuild the shell.
let lastShellTheme;
function storedShellTheme() {
  if (lastShellTheme === undefined) {
    lastShellTheme = readShellTheme(path.join(app.getPath('userData'), 'shell-theme.json'), fs, log);
  }
  return lastShellTheme;
}

function statusScreenUrl(title, subtitle, theme) {
  return renderStatusScreen(title, subtitle, {...(theme || storedShellTheme() || {
    mode: nativeTheme && !nativeTheme.shouldUseDarkColors ? 'light' : 'dark',
  }), failed: !!startupFailure, managed: !DEV_CLIENT,
  recovering: automaticRecoveryStarted && !startupFailure,
  recoveryAvailable: !DEV_CLIENT && !!recoveryPoint(fs, REPO_ROOT, readDurable(UPGRADE_STATE))});
}

function loadWindowUrl(win, url) {
  if (win.isDestroyed()) return;
  win._sbStatusUrl = url.startsWith('data:text/html') ? url : null;
  const label = url.startsWith('data:') ? 'status screen' : url;
  win.loadURL(url).catch((error) => log(`Window navigation failed (${label}): ${error.message}`));
}

function showUpdatingScreen(title, subtitle) {
  updateStatus = { title, subtitle };
  ensureWindow();
  buildAppMenu();
  refreshTrayMenu();
  for (const w of windows) loadWindowUrl(w, statusScreenUrl(title, subtitle, w._sbTheme));
}

// Stop the stack, git pull, reinstall deps, then relaunch Electron. Relaunch
// re-runs this shell (picks up main.js changes) and re-spawns the stack (picks
// up backend changes); DB migrations run automatically on the next boot.
async function runUpdate(trigger, rebuildAfter = false) {
  if (isUpdating || DEV_CLIENT) return;
  isUpdating = true;
  log(`Update starting (trigger=${trigger})`);
  // Verify Git before stopping a working backend, repairing only this process's PATH.
  try {
    prepareGit();
  } catch (error) {
    log(`Update aborted: Git check failed (code=${error.code || error.status || 'unknown'}); no changes applied`);
    isUpdating = false;
    buildAppMenu();
    refreshTrayMenu();
    dialog.showErrorBox(
      'Sales Buddy Update',
      'Git could not be located or run, so the update could not start.\n\n' +
      'No update changes were applied. Open Help > Open Logs Folder for details. ' +
      'If Git is missing, install Git for Windows and try again.'
    );
    return;
  }
  showUpdatingScreen();
  try {
    if (!stopStack()) throw new Error('Backend teardown did not complete');
    await runStep('git', ['fetch', 'origin', 'main'], REPO_ROOT);
    await coordinator('prepare', ['--target', 'origin/main',
      ...(rebuildAfter ? ['--shell-rebuild'] : [])]);
    showUpdatingScreen('Installing the update',
      'Verifying the update and database before restarting Sales Buddy.');
    await coordinator('apply');
    if (rebuildAfter) {
      // The incoming update touches the Electron shell (a git pull alone won't
      // apply main.js changes bundled in the exe). Chain the shell rebuild in
      // the same motion instead of relaunching the stale shell. runRebuild owns
      // the relaunch/exit from here.
      log('Update applied; desktop-app rebuild pending');
      await runRebuild('update');
      return;
    }
    log('Update applied; relaunching for readiness verification');
    showUpdatingScreen('Restarting Sales Buddy', 'The new workspace must pass readiness checks.');
    isQuitting = true;
    relaunchVisible();
    exitShell();
  } catch (e) {
    log('Update stopped before readiness was accepted');
    showFailure('update');
  }
}

// Rebuild the Electron shell from the current on-disk repo source, then relaunch.
// Two phases:
//   1. Build a fresh shell (build.ps1 -SkipSign) into electron/dist/win-unpacked
//      WHILE we're still alive. That dir is separate from the live electron-dist,
//      so there's no file conflict, a "Building..." splash covers the slow part,
//      and a build failure leaves the current app running (we just relaunch).
//   2. A running exe can't overwrite its own files, so hand off to a DETACHED
//      helper (migrate-to-electron.ps1 -SkipPull) that waits for our exe handle
//      to release, stages the freshly built shell into electron-dist, repoints
//      autostart/shortcuts, and relaunches. Then we exit so it can take the lock.
// Per decision 4 this is a full teardown (Option B): before-quit tears the
// backend down and the new shell boots it fresh - simpler and race-free.
// May be called standalone (Danger Zone button) or chained from runUpdate.
async function runRebuild(trigger) {
  if (DEV_CLIENT) return;
  isUpdating = true; // idempotent: already true when chained from runUpdate
  log(`Shell rebuild starting (trigger=${trigger})`);
  if (!stopStack()) {
    await coordinator('fail', ['--phase', 'shell']).catch(() => {});
    showFailure('shell');
    return;
  }

  if (!fs.existsSync(BUILD_SCRIPT) || !fs.existsSync(MIGRATE_SCRIPT)) {
    await coordinator('fail', ['--phase', 'shell']).catch(() => {});
    showFailure('shell');
    return;
  }

  showUpdatingScreen(
    'Building the desktop app',
    'Applying a desktop-app update. This takes a minute or two, then Sales Buddy restarts itself.'
  );

  // Phase 1: build (guarded - failure leaves the current shell intact).
  try {
    await runStep(
      'powershell.exe',
      ['-ExecutionPolicy', 'Bypass', '-NoProfile', '-File', BUILD_SCRIPT, '-SkipSign'],
      REPO_ROOT
    );
  } catch (e) {
    await coordinator('fail', ['--phase', 'shell']).catch(() => {});
    showFailure('shell');
    return;
  }

  // Phase 2: hand off to a helper that stages the freshly built shell and
  // relaunches. It uses the win-unpacked we just built (no -Rebuild) and skips
  // the pull. TWO Windows gotchas handled here:
  //   1. Job object: Electron puts spawned children in a job object that is
  //      terminated when the app exits. A plain `spawn(..., {detached:true})`
  //      helper therefore gets KILLED the instant we app.exit() - which is
  //      exactly why an earlier version built the shell but never restaged. We
  //      launch through `cmd /c start`, which starts the helper in a process that
  //      breaks out of that job so it survives our exit. We also wait for the
  //      launcher to actually fire `start` before exiting.
  //   2. Blindness: the helper's output is teed to logs/shell-rebuild.log so a
  //      failure in this phase is diagnosable instead of silent.
  log('Build complete; handing off to restage helper');
  const rebuildLog = path.join(LOG_DIR, 'shell-rebuild.log');
  const helperCmd = path.join(REPO_ROOT, 'data', 'shell-rebuild-helper.cmd');
  try {
    fs.mkdirSync(path.dirname(helperCmd), { recursive: true });
    fs.writeFileSync(
      helperCmd,
      '@echo off\r\n' +
      `cd /d "${REPO_ROOT}"\r\n` +
      `powershell.exe -ExecutionPolicy Bypass -NoProfile -File "${MIGRATE_SCRIPT}" ` +
      `-SkipPull -RecoveryOwnedByCaller > "${rebuildLog}" 2>&1\r\n` +
      `if errorlevel 1 (\r\n"${PYTHON}" "${UPGRADE_SCRIPT}" --repo "${REPO_ROOT}" ` +
      `fail --phase shell\r\n"${PYTHON}" "${UPGRADE_SCRIPT}" --repo "${REPO_ROOT}" ` +
      `launch-recovery\r\nif errorlevel 1 "${PYTHON}" "${UPGRADE_SCRIPT}" ` +
      `--repo "${REPO_ROOT}" launch-desktop\r\n)\r\n`
    );
    let settled = false;
    let handoffTimer;
    const finishExit = (code) => {
      if (settled) return;
      settled = true;
      clearTimeout(handoffTimer);
      if (code !== 0) {
        coordinator('fail', ['--phase', 'shell']).catch(() => {}).finally(() => showFailure('shell'));
        return;
      }
      isQuitting = true;
      exitShell();
    };
    // Explicit cmd /c prevents START from using /k for a batch file and leaving
    // an idle console behind. START still breaks the helper out of our job object.
    // Wait for the short-lived cmd launcher to exit (meaning `start` has fired
    // and the helper is now independent) before we quit; a safety timeout covers
    // the case where the exit event never arrives.
    const child = spawn(
      'cmd.exe', ['/d', '/c', 'start', '', '/min', 'cmd.exe', '/d', '/c', helperCmd],
      { cwd: REPO_ROOT, stdio: 'ignore', windowsHide: true }
    );
    child.on('exit', finishExit);
    child.on('error', (e) => {
      finishExit(1);
    });
    handoffTimer = setTimeout(() => finishExit(1), 10000);
  } catch (e) {
    await coordinator('fail', ['--phase', 'shell']).catch(() => {});
    showFailure('shell');
  }
}

// Poll for the web-app sentinel. Works whether the user clicked Update in the
// Electron window or in a real browser tab pointed at the same local server.
function startUpdateRequestWatcher() {
  // A prior shell that was force-killed or crashed (e.g. the installer closing us
  // via the fallback path) can leave a stale shutdown.request behind. Clear it
  // once at startup so THIS freshly-launched shell doesn't read a request meant
  // for a previous instance and immediately quit. We only honor sentinels that
  // appear AFTER we start watching.
  try { fs.unlinkSync(SHUTDOWN_REQUEST_FILE); } catch (_) { /* not present */ }
  setInterval(() => {
    try {
      // Installer asking us to close so it can restage the shell. Quit the same
      // way the tray "Quit" does: isQuitting bypasses close-to-tray, and
      // before-quit tears the backend down. Checked before the update sentinel
      // (and regardless of isUpdating) so a shutdown request always wins.
      if (fs.existsSync(SHUTDOWN_REQUEST_FILE)) {
        try { fs.unlinkSync(SHUTDOWN_REQUEST_FILE); } catch (_) { /* ignore */ }
        log('Shutdown requested (installer sentinel) - quitting cleanly');
        isQuitting = true;
        app.quit();
        return;
      }
      if (isUpdating) return;
      // Rebuild request (Danger Zone failsafe): rebuild the shell from the
      // current on-disk source, no git pull.
      if (fs.existsSync(REBUILD_REQUEST_FILE)) {
        try { fs.unlinkSync(REBUILD_REQUEST_FILE); } catch (_) { /* ignore */ }
        runRebuild('web');
        return;
      }
      if (fs.existsSync(UPDATE_REQUEST_FILE)) {
        // Content 'rebuild' = the incoming update touches the shell, so chain a
        // rebuild after the pull. Anything else (a timestamp) = pull + relaunch.
        let content = '';
        try { content = fs.readFileSync(UPDATE_REQUEST_FILE, 'utf8'); } catch (_) { /* ignore */ }
        try { fs.unlinkSync(UPDATE_REQUEST_FILE); } catch (_) { /* ignore */ }
        const rebuildAfter = content.trim().toLowerCase() === 'rebuild';
        runUpdate('web', rebuildAfter);
      }
    } catch (_) { /* ignore */ }
  }, 1500);
}

// Compare the local HEAD against its upstream. Prompts to update when behind;
// when interactive, also reports "up to date" and surfaces errors.
async function checkForUpdates(interactive) {
  if (isUpdating) return;
  try {
    await runStep('git', ['fetch', '--quiet'], REPO_ROOT);
    const out = await runStep('git', ['rev-list', '--count', 'HEAD..@{u}'], REPO_ROOT);
    const behind = parseInt(out, 10) || 0;
    if (behind > 0) {
      const choice = dialog.showMessageBoxSync({
        type: 'question',
        buttons: ['Update Now', 'Later'],
        defaultId: 0,
        cancelId: 1,
        title: 'Sales Buddy',
        message: `An update is available (${behind} new change${behind === 1 ? '' : 's'}).`,
        detail: 'Sales Buddy will restart to apply the update.',
      });
      if (choice === 0) runUpdate('menu');
    } else if (interactive) {
      dialog.showMessageBox({
        type: 'info', title: 'Sales Buddy', buttons: ['OK'],
        message: "You're up to date.",
      });
    }
  } catch (e) {
    const msg = (e && e.message) || String(e);
    log(`Update check failed: ${msg}`);
    if (interactive) {
      dialog.showErrorBox('Sales Buddy', `Could not check for updates:\n\n${msg}`);
    }
  }
}

// ---------------------------------------------------------------------------
// Window + tray
// ---------------------------------------------------------------------------

// The whole app is same-origin HTTP navigation served from the local backend,
// so navigations must stay INSIDE the window; only genuinely off-site links
// (MSX, aka.ms, etc. - all target=_blank) go to the real browser. The old check
// was a string-prefix allowlist for exactly "localhost:PORT" / "127.0.0.1:PORT".
// That breaks on machines where the window's origin isn't one of those exact
// spellings - e.g. it loaded via [::1] (IPv6 localhost), the machine hostname,
// or the LAN IP because waitress binds 0.0.0.0. There, EVERY relative link
// resolves to that origin, fails the allowlist, and gets shoved to the browser
// (the "every GET opens a new browser window" bug). Fix: treat a URL as internal
// if it shares the host of the page we're currently on (covers all relative
// links regardless of the window's actual origin) or is any loopback host.
function safeUrl(wc) {
  try { return (wc && wc.getURL()) || ''; } catch (_) { return ''; }
}

// The focused app window (for menu actions), or the most recent one.
function activeWindow() {
  const f = BrowserWindow.getFocusedWindow();
  if (f && windows.has(f) && !f.isDestroyed()) return f;
  const arr = [...windows].filter((w) => !w.isDestroyed());
  return arr.length ? arr[arr.length - 1] : null;
}

function reloadAllWindows() {
  for (const w of windows) loadWindowUrl(w, BASE_URL);
}

function isInternalUrl(target, fromUrl) {
  let u;
  try { u = new URL(target); } catch (_) { return true; } // relative/unparsable
  const scheme = u.protocol;
  if (scheme === 'data:' || scheme === 'blob:' || scheme === 'about:') return true;
  if (scheme !== 'http:' && scheme !== 'https:') return false; // mailto:, tel:, ...
  // Same host as the page the link came from -> in-app navigation.
  try {
    const cur = new URL(fromUrl || '');
    if (cur.host && u.host === cur.host) return true;
  } catch (_) { /* no current page yet */ }
  // Any loopback host (any spelling, any port) is this machine's own backend.
  const host = u.hostname.replace(/^\[|\]$/g, '').toLowerCase();
  return host === 'localhost' || host === '127.0.0.1' || host === '::1';
}

// Shared options for every app window.
const WINDOW_OPTS = {
  show: false,
  title: 'Sales Buddy',
  icon: ICON,
  backgroundColor: '#0d1117',
  ...(IS_WIN ? {
    titleBarStyle: 'hidden',
    titleBarOverlay: {color: '#292d32', symbolColor: '#e7eaf0', height: TITLE_BAR_HEIGHT},
  } : {}),
  autoHideMenuBar: false,
  webPreferences: {
    contextIsolation: true,
    nodeIntegration: false,
    preload: path.join(__dirname, 'preload.js'),
  },
};

// Open a NEW app window (browser-tab style). Every window is an independent view
// of the same local backend - the server is the shared state - so this is nearly
// free. Used by File > New Window, the tray, and internal-link "open in new
// window" (middle-click / Ctrl+click / right-click).
function openNewWindow(url) {
  const {maximized, ...placement} = windowState.placement(windows.size > 0);
  const theme = IS_WIN ? storedShellTheme() : null;
  const win = new BrowserWindow(theme ? {
    ...WINDOW_OPTS,
    ...placement,
    backgroundColor: theme.backgroundColor,
    titleBarOverlay: {
      color: theme.color, symbolColor: theme.symbolColor, height: TITLE_BAR_HEIGHT,
    },
  } : {...WINDOW_OPTS, ...placement});
  windows.add(win);
  configureWindow(win);
  loadWindowUrl(win, startupFailure ? statusScreenUrl(updateStatus.title, updateStatus.subtitle)
    : isUpdating ? statusScreenUrl(
    updateStatus.title, updateStatus.subtitle
  ) : isBooting ? statusScreenUrl(
    'Starting Sales Buddy', 'Waiting for the local backend. This window will open automatically.'
  ) : (url || BASE_URL));
  win.once('ready-to-show', () => {
    if (maximized) win.maximize();
    windowState.track(win);
    win.show();
  });
  return win;
}

// Boot / tray "Open": make sure at least one window is showing. Idempotent so a
// second-instance during boot (or a double server-ready) can't spawn an orphaned
// duplicate window.
function ensureWindow() {
  const alive = [...windows].filter((w) => !w.isDestroyed());
  if (alive.length) {
    const w = activeWindow() || alive[alive.length - 1];
    if (w.isMinimized()) w.restore();
    w.show();
    w.focus();
    return w;
  }
  return openNewWindow();
}

// Wire the browser-like behavior onto a window: title mirroring, internal-vs-
// external nav gating, open-links-in-new-window, F5, the right-click menu, and
// the close-to-tray-on-last-window rule.
function configureWindow(win) {
  const wc = win.webContents;
  wc.ipc.handle('shell:status-action', (event, action) => {
    if (DEV_CLIENT || !startupFailure || !trustedStatusEvent(event, win) ||
        !['retry', 'export', 'recover'].includes(action)) {
      return {ok: false, message: 'Action unavailable.'};
    }
    return statusAction(action);
  });
  inputFocusDiagnostics?.attach(win);
  function notifyLoading(loading) {
    if (win.isDestroyed() || wc.isDestroyed()) return;
    try {
      wc.send('shell:loading', loading);
    } catch (error) {
      log(`Could not update page loading feedback: ${error.message}`);
    }
  }
  wc.on('did-stop-loading', () => notifyLoading(false));
  if (IS_WIN) attachShellMenu(win, PORT, () => Menu.getApplicationMenu(), log,
    () => screen.getCursorScreenPoint());
  if (IS_WIN) attachShellTheme(win, PORT, log, (theme) => {
    if (JSON.stringify(lastShellTheme) === JSON.stringify(theme)) return;
    lastShellTheme = theme;
    try {
      fs.writeFileSync(path.join(app.getPath('userData'), 'shell-theme.json'),
        JSON.stringify(theme), 'utf8');
    } catch (error) {
      log(`Could not remember shell theme for next startup: ${error.message}`);
    }
  });
  wc.on('did-finish-load', () => {
    if (!/^https?:/.test(safeUrl(wc)) || !wc.executeJavaScript) return;
    wc.executeJavaScript(
      '({mode:document.documentElement.dataset.sbMode,family:document.documentElement.dataset.sbFamily})'
    ).then((theme) => { win._sbTheme = theme; })
      .catch((error) => log(`Could not read page theme: ${error.message}`));
  });
  let cancelRecovery = null;
  let recoveryTimer = null;
  const stopRecovery = () => {
    clearTimeout(recoveryTimer);
    recoveryTimer = null;
    if (cancelRecovery) cancelRecovery();
    cancelRecovery = null;
  };
  win.on('closed', stopRecovery);
  wc.on('did-start-navigation', (_event, url, inPlace, isMainFrame) => {
    if (isMainFrame && /^https?:/.test(url)) {
      stopRecovery();
      if (!inPlace) notifyLoading(true);
    }
  });
  wc.on('did-fail-load', (_event, code, description, url, isMainFrame) => {
    if (!isMainFrame || code === -3 || isQuitting || isUpdating) return;
    log(`Page load failed: code=${code}, reason=${description}, url=${url}`);
    let failed;
    try { failed = new URL(url); } catch (_) { return; }
    const host = failed.hostname.replace(/^\[|\]$/g, '').toLowerCase();
    if (!['localhost', '127.0.0.1', '::1'].includes(host) ||
        failed.port !== String(PORT)) return;
    stopRecovery();
    loadWindowUrl(win, statusScreenUrl(
      'Reconnecting to Sales Buddy',
      'The local backend is unavailable. Retrying automatically. Help > Open Logs Folder has details.',
      win._sbTheme
    ));
    recoveryTimer = setTimeout(() => {
      recoveryTimer = null;
      cancelRecovery = waitForServer(() => {
        cancelRecovery = null;
        if (win.isDestroyed() || isQuitting || isUpdating) return;
        log(`Backend ready; retrying page: ${url}`);
        loadWindowUrl(win, url);
      });
    }, 1000);
  });
  wc.on('render-process-gone', (_event, details) => {
    log(`Renderer exited: reason=${details.reason}, exitCode=${details.exitCode}`);
  });

  // Mirror the page's <title> (already ends in "- Sales Buddy"); fall back to the
  // bare app name when a page provides none.
  win.on('page-title-updated', (e) => {
    e.preventDefault();
    win.setTitle(wc.getTitle() || 'Sales Buddy');
  });

  // Internal target=_blank / window.open / middle-click / Ctrl+click -> a managed
  // NEW app window. Genuinely off-site links -> the real browser.
  wc.setWindowOpenHandler(({ url }) => {
    if (isInternalUrl(url, safeUrl(wc))) {
      openNewWindow(url);
      return { action: 'deny' };
    }
    shell.openExternal(url);
    return { action: 'deny' };
  });

  // Full-page navigations stay in-window unless they're genuinely off-site.
  wc.on('will-navigate', (e, url) => {
    if (!isInternalUrl(url, safeUrl(wc))) {
      e.preventDefault();
      log(`nav -> external browser: ${url} (from ${safeUrl(wc)})`);
      shell.openExternal(url);
    }
  });

  // Keep the Back/Forward menu state synced to whichever window is active.
  wc.on('did-navigate', buildAppMenu);
  wc.on('did-navigate-in-page', buildAppMenu);
  win.on('focus', buildAppMenu);

  // F5 reloads (Ctrl+R / Ctrl+Shift+R come from the View menu roles).
  wc.on('before-input-event', (event, input) => {
    if (input.type === 'keyDown' && input.key === 'F5') wc.reload();
  });

  // Browser-style right-click menu (Electron ships none). Adds "Open Link in New
  // Window" for internal links.
  wc.on('context-menu', (_e, params) => {
    const h = wc.navigationHistory;
    const items = [
      { label: 'Back', enabled: !!(h && h.canGoBack()), click: () => { if (h.canGoBack()) h.goBack(); } },
      { label: 'Forward', enabled: !!(h && h.canGoForward()), click: () => { if (h.canGoForward()) h.goForward(); } },
      { role: 'reload' },
    ];
    if (params.linkURL && isInternalUrl(params.linkURL, safeUrl(wc))) {
      items.push({ type: 'separator' });
      items.push({ label: 'Open Link in New Window', click: () => openNewWindow(params.linkURL) });
    }
    if (params.mediaType === 'image') {
      items.push({ type: 'separator' });
      items.push({ label: 'Copy Image', enabled: params.hasImageContents,
        click: () => wc.copyImageAt(params.x, params.y) });
    }
    items.push(
      { type: 'separator' },
      { role: 'cut', enabled: params.editFlags.canCut },
      { role: 'copy', enabled: params.editFlags.canCopy },
      { role: 'paste', enabled: params.editFlags.canPaste },
      { role: 'selectAll' }
    );
    Menu.buildFromTemplate(items).popup({ window: win });
  });

  // Closing a window destroys just that window; the LAST window hides to tray
  // instead (keeps the background worker alive). A real quit closes everything.
  win.on('close', (e) => {
    if (isQuitting || DEV_CLIENT) return;
    const alive = [...windows].filter((w) => !w.isDestroyed());
    if (alive.length > 1) return; // others remain -> let this one close
    e.preventDefault();
    win.hide();
  });

  win.on('closed', () => windows.delete(win));
}

// Direct-action navigation bound to the active page's history. Used by the
// top-level "< Back" / "Forward >" menu buttons and their accelerators.
function navHistory() {
  const w = activeWindow();
  return (w && !w.isDestroyed()) ? w.webContents.navigationHistory : null;
}
function goBack() {
  const h = navHistory();
  if (h && h.canGoBack()) h.goBack();
}
function goForward() {
  const h = navHistory();
  if (h && h.canGoForward()) h.goForward();
}

// Native application menu. Gives the shell the standard File/Edit/View/Window/
// Help structure users expect from a desktop app (plus our own actions). The
// leading "< Back" / "Forward >" entries are top-level buttons: clicking them
// navigates immediately, no submenu.
function buildAppMenu() {
  const h = navHistory();
  const template = [
    {
      label: 'File',
      submenu: [
        {
          label: 'New Window',
          accelerator: 'CmdOrCtrl+N',
          click: () => openNewWindow(),
        },
        { label: 'Open in Browser', click: () => shell.openExternal(BASE_URL) },
        { type: 'separator' },
        { label: 'Check for Updates...', enabled: !isUpdating && !DEV_CLIENT,
          click: () => checkForUpdates(true) },
        {
          label: 'Restart Backend',
          enabled: !isUpdating && !DEV_CLIENT,
          click: () => {
            retryStartup();
          },
        },
        { type: 'separator' },
        {
          label: 'Close Window',
          accelerator: 'CmdOrCtrl+W',
          click: () => { const w = activeWindow(); if (w) w.close(); },
        },
      ],
    },
    {
      label: 'Edit',
      submenu: [
        { role: 'undo' },
        { role: 'redo' },
        { type: 'separator' },
        { role: 'cut' },
        { role: 'copy' },
        { role: 'paste' },
        { role: 'selectAll' },
        { type: 'separator' },
        {
          label: 'Find in Page',
          accelerator: 'CmdOrCtrl+F',
          click: () => { const w = activeWindow(); if (w) w.webContents.send('find:show'); },
        },
      ],
    },
    {
      label: 'View',
      submenu: [
        { role: 'reload' },
        { role: 'forceReload' },
        { role: 'toggleDevTools' },
        { type: 'separator' },
        { role: 'resetZoom' },
        { role: 'zoomIn' },
        { role: 'zoomOut' },
        { type: 'separator' },
        { role: 'togglefullscreen' },
        { type: 'separator' },
        {
          label: 'Use GPU Rendering'
            + (useGpuRendering !== GPU_RENDERING_AT_STARTUP ? ' (restart required)' : ''),
          type: 'checkbox',
          checked: useGpuRendering,
          enabled: !isUpdating,
          click: changeGpuRendering,
        },
      ],
    },
    {
      label: 'Window',
      submenu: [
        { role: 'minimize' },
      ],
    },
    {
      role: 'help',
      submenu: [
        { label: 'Open Logs Folder', click: () => shell.openPath(LOG_DIR) },
        { label: 'Save Input Focus Diagnostics...', click: saveInputFocusDiagnostics },
        { label: 'Open App Folder', click: () => shell.openPath(REPO_ROOT) },
        { type: 'separator' },
        { label: 'About Sales Buddy', click: showAbout },
      ],
    },
    {
      label: '< Back',
      enabled: !!(h && h.canGoBack()),
      accelerator: 'Alt+Left',
      click: goBack,
    },
    {
      label: 'Forward >',
      enabled: !!(h && h.canGoForward()),
      accelerator: 'Alt+Right',
      click: goForward,
    },
  ];
  const menu = Menu.buildFromTemplate(template);
  Menu.setApplicationMenu(menu);
  if (IS_WIN) {
    for (const win of windows) {
      if (!win.isDestroyed()) win.webContents.send('shell:menu-state', menuSnapshot(menu));
    }
  }
}

async function saveInputFocusDiagnostics() {
  try {
    if (!inputFocusDiagnostics) throw new Error('Input focus diagnostics are not running.');
    await inputFocusDiagnostics.markIncident();
    const options = {
      title: 'Save Input Focus Diagnostics',
      defaultPath: path.join(app.getPath('documents'),
        `SalesBuddy-input-focus-${new Date().toISOString().replace(/[:.]/g, '-')}.jsonl`),
      filters: [{name: 'Diagnostic log', extensions: ['jsonl']}],
    };
    const win = activeWindow();
    const result = win ? await dialog.showSaveDialog(win, options)
      : await dialog.showSaveDialog(options);
    if (result.canceled) return;
    if (!result.filePath) throw new Error('No diagnostic file destination was selected.');
    inputFocusDiagnostics.save(result.filePath);
  } catch (error) {
    log(`Could not save input focus diagnostics: ${error.message}`);
    dialog.showErrorBox('Could not save input focus diagnostics',
      `${error.message}\nThe original logs remain in Help > Open Logs Folder.`);
  }
}

function showAbout() {
  const opts = {
    type: 'info',
    title: 'About Sales Buddy',
    message: 'Sales Buddy',
    detail:
      `Version ${APP_VERSION}\n` +
      `Electron ${process.versions.electron}  •  ` +
      `Chromium ${process.versions.chrome}  •  Node ${process.versions.node}\n\n` +
      'A note-taking desktop app for Azure technical sellers.',
    buttons: ['OK'],
    icon: fs.existsSync(ICON) ? ICON : undefined,
    noLink: true,
  };
  const w = activeWindow();
  if (w) dialog.showMessageBox(w, opts); else dialog.showMessageBox(opts);
}

function showWindow() {
  // During boot the first window is deferred until /health answers, so a tray
  // click or second-instance must not create an early "Not Running" window.
  // Remember the request so it fires once boot completes (covers a minimized
  // boot and the installer's Finish launch racing our startup).
  if (isBooting) { pendingShowRequest = true; return; }
  // Un-hide the window that was last closed to tray, if any; else ensure one.
  const hidden = [...windows].find((w) => !w.isDestroyed() && !w.isVisible());
  if (hidden) {
    if (hidden.isMinimized()) hidden.restore();
    hidden.show();
    hidden.focus();
    return;
  }
  ensureWindow();
}

function createTray() {
  tray = new Tray(ICON);
  tray.setToolTip('Sales Buddy');
  refreshTrayMenu();
  tray.on('click', showWindow);
  tray.on('double-click', showWindow);
}

function refreshTrayMenu() {
  if (!tray) return;
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: 'Open Sales Buddy', click: showWindow },
    { label: 'New Window', click: () => openNewWindow() },
    { label: 'Open in Browser', click: () => shell.openExternal(BASE_URL) },
    { type: 'separator' },
    { label: 'Check for Updates', enabled: !isUpdating, click: () => checkForUpdates(true) },
    { label: 'Restart Backend', enabled: !isUpdating,
      click: () => { retryStartup(); } },
    { type: 'separator' },
    { label: 'Quit', click: () => { isQuitting = true; app.quit(); } },
  ]));
}

// ---------------------------------------------------------------------------
// App lifecycle
// ---------------------------------------------------------------------------

// Single instance: focus the existing window instead of launching a second copy.
if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on('second-instance', showWindow);

  app.whenReady().then(() => {
    log(`Electron ready (v${APP_VERSION}, packaged=${app.isPackaged}, repo=${REPO_ROOT})`);
    inputFocusDiagnostics = createInputFocusDiagnostics({
      app, port: PORT, logDir: LOG_DIR, log, gpuRendering: GPU_RENDERING_AT_STARTUP,
    });
    windowState.watchDisplays();
    // Group under one taskbar icon and identify our notifications on Windows.
    if (IS_WIN) app.setAppUserModelId('com.salesbuddy.desktop');
    buildAppMenu();
    const pending = !DEV_CLIENT && readDurable(UPGRADE_STATE);
    if (!DEV_CLIENT) {
      if (pending && (pending.notification_pending ||
          !['ready', 'restored', 'starting'].includes(pending.phase) ||
          (pending.phase === 'starting' && pending.needs_shell_rebuild &&
            !bundledShellMatchesSource()))) {
        showFailure('pending-update');
      } else {
        startStack();
      }
      createTray();
      startUpdateRequestWatcher();
    }
    if (!shouldBootHidden() || pendingShowRequest) ensureWindow();
    waitForServer(() => {
      acceptReadyWorkspace();
      // Boot straight to the tray (no window) for an automatic launch when the
      // user asked to start minimized, or when forced (installer warm-up) -
      // unless a show was already requested during boot (e.g. the installer's
      // Finish launch fired a second-instance while we were still starting).
      if (shouldBootHidden() && !pendingShowRequest) {
        log('Starting minimized to the system tray.');
      }
      // Quiet check shortly after boot: only prompts if an update is available.
      if (!DEV_CLIENT) setTimeout(() => checkForUpdates(false), 5000);
    }, () => {
      if (!shouldBootHidden() || pendingShowRequest) {
        showUpdatingScreen(
          'Starting Sales Buddy',
          'Startup is taking longer than usual. Retrying automatically. Help > Open Logs Folder has details.'
        );
      }
    });
  });

  // Stay alive in the tray when the window is closed.
  app.on('window-all-closed', (e) => {
    if (DEV_CLIENT) app.quit();
    // Intentionally do nothing (don't quit) - the tray keeps us running.
  });

  app.on('before-quit', () => {
    inputFocusDiagnostics?.shutdown();
    windowState.shutdown();
    isQuitting = true;
    if (!DEV_CLIENT) stopStack();
  });
}
