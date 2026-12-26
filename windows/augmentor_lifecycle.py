"""augmentor_lifecycle.py - safe lifecycle controls for the Hermes augmentor
(Project Context 1.0.0 + Project Flow 1.0.0 + Red-team Ops 1.0.0 + Hermes+++ 1.0.0) on this PC.

One launcher over the existing supported Hermes CLI only: hermes plugins /
tools / gateway / doctor / acp / backup. No new service, no PATH change, no
process is ever killed, nothing is installed or enabled implicitly, and no
destructive verb runs without confirmation. Check idle boards yourself,
especially before backup, restore or update.

Verbs
  health      status + health checks (read-only, safe to repeat)
  diagnose    redacted diagnostics bundle (read-only, safe to repeat)
  status      machine-readable status snapshot (read-only)
  start       open the operator CLI at the shop project (never in a worker)
  stop        graceful shutdown: guidance and optional idle check only
  backup      own snapshot + optional supported `hermes backup` archive
  update      check-updates (read-only) / apply a reviewed archive
  disable     plugins+toolsets off (state-changing, confirmation required)
  enable      re-enable (state-changing, confirmation required)
  uninstall   remove plugin code only, keep data (confirmation required)
  restore     roll back code/data from a launcher snapshot (confirmation)
  codex-check verify the pinned optional Codex CLI and its login state

Isolation: set HERMES_HOME to a disposable copy and AUGMENTOR_ISOLATED=1 to
exercise state-changing verbs without touching the live profile.
"""

import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

LOCAL = Path(os.environ['LOCALAPPDATA'])
LIVE = LOCAL / 'hermes'
CLI = LOCAL / 'Microsoft/WindowsApps/hermes.exe'
LAUNCHER_DIR = Path(__file__).resolve().parent
BACKUP_ROOT = LAUNCHER_DIR / 'backups'
PINS = {
    'project-context': 'cbba086232f7d4409c5633448137ff385477dc2c3715b63b9063359f4edd1eab',
    'project-flow': 'e120a145ca250e4bfb9533689056fc50695f4c10575a60d46d85f0542089248c',
    'redteam-ops': '8d95f3b12e1b4c4a0988550094f1de378a6b74b3c121108c588a43338baa3bb6',
    'hermes-plus-plus': 'a4904b379852b12f9a3ba27838fdcee64c51478afa09d3c2caaa9c8cdc878c72',
}
PLUGIN_NAMES = tuple(PINS)
TOOLSETS = ('project_flow', 'project_context', 'redteam_ops', 'hermes_plus_plus')
CODEX = LOCAL / 'HermesAugmentor/codex-0.177.3/bin/codex.exe'
BINARY_SHA = '93964f27dbf1e66e88abb933a8dc31e8e8985228ed3a12d001edff8753d082c2'
PLATFORM = 'cli'
# Single strict host gate; a manifest-only change must not enable a new host.
REHEARSED_AGENT = 'Hermes Agent v1.0.8 - stable'
STATE_CHANGING = {'disable', 'enable', 'uninstall', 'update', 'restore'}
CONFIRM_WORD = 'REMOVE-AUGMENTOR'
WORKER_KEYS = ('HERMES_KANBAN_WORKSPACE', 'HERMES_KANBAN_TASK', 'HERMES_DELEGATED_CHILD_CONTEXT')
SECRET_PATTERNS = [
    (re.compile(r'(?i)\bsk-[a-z0-9]{8,}\b'), 'REDACTED'),
    (re.compile(r'(?i)(bearer\s+)[a-z0-9._\-]{8,}'), r'\1REDACTED'),
    (re.compile(r'(?i)((?:api[_-]?key|token|secret|password|passwd|authorization)\s*[:=]\s*)(\S+)'), r'\1REDACTED'),
    (re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b'), 'REDACTED'),
    (re.compile(r'(?i)\b([a-f0-9]{40,64})\b'), 'REDACTED-HEX'),
]


class Stop(Exception):
    """Actionable error; prints as 'STOP: <message>' and exits 2."""


def require(ok, message):
    if not ok:
        raise Stop(message)


# ------------------------------------------------------------------ helpers

def redact(text):
    for pattern, repl in SECRET_PATTERNS:
        text = pattern.sub(repl, text)
    return text


def emit(text, log=None):
    safe = redact(text)
    try:
        print(safe)
    except UnicodeEncodeError:
        print(safe.encode('ascii', 'replace').decode())
    if log is not None:
        log.write(safe + '\n')


def profile_args():
    return [] if ISOLATED or PROFILE == 'default' else ['-p', PROFILE]


def cli_command(*args, exe=CLI):
    selected = profile_args() if Path(exe) == CLI else []
    return [str(exe), *selected, *map(str, args)]


def run(*args, exe=CLI, timeout=120):
    p = subprocess.run(cli_command(*args, exe=exe), cwd=LOCAL, capture_output=True,
                       stdin=subprocess.DEVNULL, encoding='utf-8', errors='replace', timeout=timeout)
    require(p.returncode == 0,
            f'{exe.name} {" ".join(cli_command(*args, exe=exe)[1:])} failed ({p.returncode}). '
            'Check the selected profile and run `augmentor.cmd diagnose`.')
    return p.stdout.strip()


def digest(path):
    require(path.is_file() and path.resolve() == path, f'Not a local regular file: {path}')
    with path.open('rb') as reader:
        return hashlib.file_digest(reader, 'sha256').hexdigest()


def tree_digest(base, name):
    files = sorted(f.relative_to(base).as_posix() + ':' + digest(f) for f in base.rglob('*')
                   if f.is_file() and '__pycache__' not in f.parts)
    require(bool(files), f'{name}: no files found under {base}')
    return hashlib.sha256('\n'.join(files).encode()).hexdigest(), len(files)


def isolated_home():
    """Disposable copy mode: HERMES_HOME is not the live default profile."""
    env = os.getenv('HERMES_HOME')
    if not env:
        return None
    root = Path(env).resolve()
    if root == LIVE.resolve():
        return None
    if os.getenv('AUGMENTOR_ISOLATED') != '1':
        raise Stop('HERMES_HOME points away from the live profile. To operate on a disposable '
                   'copy also set AUGMENTOR_ISOLATED=1; otherwise unset HERMES_HOME.')
    require(root.is_dir() and any(word in root.name.lower()
                                  for word in ('trial', 'isolated', 'rehearsal')),
            'AUGMENTOR_ISOLATED=1 needs a disposable copy directory '
            '(name containing trial/isolated/rehearsal).')
    return root


ACTIVE = LIVE
PROFILE = 'default'
REQUESTED_PROFILE = None
ISOLATED = False


def discover_profile():
    if REQUESTED_PROFILE:
        require(re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}', REQUESTED_PROFILE),
                'Invalid profile name.')
        return REQUESTED_PROFILE
    appdata = Path(os.getenv('APPDATA') or LOCAL / 'Roaming')
    source = appdata / 'Hermes' / 'active-profile.json'
    if not source.is_file():
        return 'default'
    require(source.resolve() == source and source.stat().st_size <= 16384,
            'Unsafe Desktop active-profile file.')
    data = json.loads(source.read_text(encoding='utf-8-sig'))
    profiles = data.get('connectionProfiles', {})
    selected = profiles.get('local', 'default') if isinstance(profiles, dict) else 'default'
    require(isinstance(selected, str) and re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}', selected),
            'Invalid Desktop active profile.')
    return selected


def activate():
    global ACTIVE, PROFILE, ISOLATED
    iso = isolated_home()
    ISOLATED = iso is not None
    require(not iso or not REQUESTED_PROFILE, 'Do not combine --profile with an isolated HERMES_HOME.')
    PROFILE = 'default' if iso else discover_profile()
    ACTIVE = iso if iso else (LIVE if PROFILE == 'default' else LIVE / 'profiles' / PROFILE)
    return ACTIVE


def worker_guard():
    for key in WORKER_KEYS:
        if os.getenv(key):
            raise Stop('This is a dispatched worker/child session; state changes and operator '
                       'chat are refused here. Open a local operator terminal instead.')


def confirm_guard(verb):
    require(os.getenv('AUGMENTOR_CONFIRM') == CONFIRM_WORD,
            f'Refusing to {verb} without confirmation. After checking boards are idle, re-run '
            f'with AUGMENTOR_CONFIRM={CONFIRM_WORD} (or use --dry-run first).')


def health_guards():
    home = activate()
    require(CLI.is_file(), f'Hermes CLI not found at {CLI}. Start Hermes Desktop once or reinstall.')
    require(home.is_dir() and home.resolve() == home, f'Profile home not found or redirected: {home}.')
    require(Path(run('config', 'path')).resolve() == (home / 'config.yaml').resolve(),
            f'CLI/Desktop profile mismatch; expected {PROFILE}.')


def check_code():
    for name, pin in PINS.items():
        base = ACTIVE / 'plugins' / name
        require(base.is_dir(), f'{name} missing. Reinstall from the reviewed release.')
        got, count = tree_digest(base, name)
        require(got == pin,
                f'{name} was changed on disk (files={count}). Restore the reviewed release '
                'or review the change before use.')


def check_plugin_data():
    if ISOLATED:
        return
    for name in PLUGIN_NAMES:
        source = ACTIVE / 'plugin-data' / name / 'settings.json'
        require(source.is_file() and source.resolve() == source and source.stat().st_size <= 131072,
                f'{name} has no local settings.json for profile {PROFILE}. Configure that profile before use.')
        data = json.loads(source.read_text(encoding='utf-8-sig'))
        if name == 'redteam-ops':
            require(data.keys() == {'version', 'engagements'} and data.get('version') == 1
                    and isinstance(data.get('engagements'), dict) and data['engagements'],
                    'Invalid redteam-ops settings. Review before use.')
        elif name == 'hermes-plus-plus':
            require(data.get('version') == 1 and data.get('default_mode') in ('moa', 'shannon', 'swe')
                    and isinstance(data.get('modes'), dict) and isinstance(data.get('providers'), dict),
                    'Invalid hermes-plus-plus settings. Review before use.')
        else:
            require('shop' in data.get('projects', {}), f'{name}: shop project is not configured for {PROFILE}.')


def playbook_installed():
    path = ACTIVE / 'skills' / 'augmentor-playbook' / 'SKILL.md'
    return path.is_file() and path.resolve() == path


def plugin_rows():
    return {p['name']: p for p in json.loads(run('plugins', 'list', '--user', '--json'))}


def toolsets_state():
    return set(json.loads(run('config', 'get', f'platform_toolsets.{PLATFORM}', '--json')))


def approval_mode():
    return json.loads(run('config', 'get', 'approvals.mode', '--json'))


def require_approvals():
    mode = approval_mode()
    require(mode in ('manual', 'smart'),
            f'Unsafe approvals.mode={mode!r} for {PROFILE}. Set `hermes'
            + ('' if PROFILE == 'default' else f' -p {PROFILE}')
            + ' config set approvals.mode manual`, then start a new chat.')
    return mode


def state_matches(want, rows):
    plugins_ok = all(rows.get(n, {}).get('status') == want for n in PLUGIN_NAMES)
    toolsets_on = bool(set(TOOLSETS) & toolsets_state())
    return plugins_ok and ((want == 'disabled') != toolsets_on)


def board_dbs():
    dbs = []
    root_db = ACTIVE / 'kanban.db'
    if root_db.is_file():
        dbs.append(root_db)
    boards = ACTIVE / 'kanban' / 'boards'
    if boards.is_dir():
        dbs += sorted(boards.glob('*/kanban.db'))
    return dbs


def kanban_idle():
    active = []
    for db in board_dbs():
        try:
            con = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
            counts = dict(con.execute('select status, count(*) from tasks group by status').fetchall())
            con.close()
        except sqlite3.Error:
            continue
        if counts.get('running') or counts.get('ready'):
            label = db.parent.name if db.parent.name != 'kanban' else 'default'
            active.append((label, counts))
    return active


def wait_idle(timeout=45):
    deadline = time.time() + timeout
    while time.time() < deadline:
        active = kanban_idle()
        if not active:
            return True
        time.sleep(3)
    return False


# ------------------------------------------------------------------- verbs

def verb_health(log=None):
    health_guards()
    check_code()
    check_plugin_data()
    version = run('--version').splitlines()[0]
    emit(version.replace('·', '-'), log)
    emit(f'profile: {PROFILE}' + (' (isolated copy)' if ISOLATED else ' (Desktop active)'
         if not REQUESTED_PROFILE else ' (explicitly selected)'), log)
    if version.replace('·', '-') != REHEARSED_AGENT:
        emit('Unrehearsed Agent version. Repeat isolated acceptance before using the plugin.', log)
    emit('augmentor-playbook skill: ' + ('installed' if playbook_installed() else 'missing'), log)
    rows = plugin_rows()
    for name in PLUGIN_NAMES:
        row = rows.get(name, {})
        require(row.get('version') == '1.0.0' and row.get('status') == 'enabled',
                f'{name} missing, changed or disabled. Run `augmentor.cmd diagnose` for detail.')
        emit(f'{name} {row["version"]} {row["status"]} - files match release', log)
    required = set(TOOLSETS) | {'kanban', 'delegation'}
    missing = sorted(required - toolsets_state())
    require(not missing, f'Missing CLI toolsets: {missing}')
    emit('CLI toolsets OK', log)
    mode = require_approvals()
    emit(f'approvals.mode: {mode} (shell confirmation required)', log)
    emit(run('acp', '--check'), log)
    active = kanban_idle()
    emit('boards idle: ' + ('yes' if not active else f'no {active}'), log)
    return 0


def verb_status(log=None):
    health_guards()
    snap = {
        'mode': 'isolated-copy' if ISOLATED else 'live',
        'profile': PROFILE,
        'home': str(ACTIVE),
        'agent_version': run('--version').splitlines()[0].replace('·', '-'),
        'gateway': run('gateway', 'status'),
        'augmentor_plugins': {n: plugin_rows().get(n, {}) for n in PLUGIN_NAMES},
        'toolsets_cli': sorted(toolsets_state()),
        'approvals_mode': json.loads(run('config', 'get', 'approvals.mode', '--json')),
        'boards': {db.parent.name: dict(sqlite3.connect(f'file:{db}?mode=ro', uri=True)
                                        .execute('select status, count(*) from tasks group by status'))
                   for db in board_dbs()},
    }
    emit(json.dumps(snap, indent=2), log)
    return 0


def verb_diagnose(log=None):
    health_guards()
    emit(('ISOLATED COPY - ' if ISOLATED else '')
         + run('--version').splitlines()[0].replace('·', '-'), log)
    for name in PLUGIN_NAMES:
        status = json.loads(run('plugins', 'validate', str(ACTIVE / 'plugins' / name), '--json'))
        checks = status.get('checks', [])
        require(status.get('ok') and checks and all(c.get('ok') for c in checks)
                and not status.get('warnings') and status.get('isolation', {}).get('host_ready'),
                f'Validation warning or failure: {name}. Do not use until resolved.')
        emit(f'{name} {len(checks)} checks OK; no warnings', log)
        emit(run('plugins', 'doctor', name, '--ci'), log)
    for args in [('gateway', 'status'), ('computer-use', 'doctor'), ('acp', '--check')]:
        emit(run(*args), log)
    doctor = subprocess.run(cli_command('doctor'), cwd=LOCAL, capture_output=True, stdin=subprocess.DEVNULL,
                            encoding='utf-8', errors='replace', timeout=180)
    emit((doctor.stdout + doctor.stderr).strip(), log)
    if doctor.returncode:
        emit(f'doctor exit: {doctor.returncode} (diagnostic results recorded above; no change made)', log)
    if not ISOLATED:
        emit(f'Diagnostics logs for {PROFILE}: {ACTIVE / "logs"}. '
             'This redacted copy stays under the launcher folder.', log)
    emit('Local compatibility checks only; nothing was installed, updated or removed.', log)
    return 0


def verb_compat(log=None):
    """Plugin-vs-host compatibility check only (alias kept from the first launcher)."""
    health_guards()
    check_code()
    check_plugin_data()
    version = run('--version').splitlines()[0]
    emit(version.replace('·', '-'), log)
    if version.replace('·', '-') != REHEARSED_AGENT:
        emit('Unrehearsed Agent version. Repeat isolated acceptance before using the plugin.', log)
    for name in PLUGIN_NAMES:
        status = json.loads(run('plugins', 'validate', str(ACTIVE / 'plugins' / name), '--json'))
        checks = status.get('checks', [])
        require(status.get('ok') and checks and all(c.get('ok') for c in checks)
                and not status.get('warnings') and status.get('isolation', {}).get('host_ready'),
                f'Validation warning or failure: {name}. Do not use until resolved.')
        emit(f'{name} {len(checks)} checks OK; no warnings', log)
        emit(run('plugins', 'doctor', name, '--ci'), log)
    emit('Local compatibility checks only, no update installed.', log)
    return 0


def verb_codex_check(log=None):
    require(digest(CODEX) == BINARY_SHA, 'Pinned Codex binary is missing or altered. Do not run it.')
    emit(run('--version', exe=CODEX), log)
    p = subprocess.run([str(CODEX), 'login', 'status'], cwd=LOCAL, capture_output=True,
                       stdin=subprocess.DEVNULL, encoding='utf-8', errors='replace', timeout=60)
    if p.returncode:
        emit('Codex login NOT verified (expected: not signed in). Sign in privately with '
             f'& "{CODEX}" login, then re-check. No model request was made.', log)
        return 3
    emit('Codex CLI reports signed in. No model request was made.', log)
    return 0


def verb_start():
    worker_guard()
    health_guards()
    check_code()
    check_plugin_data()
    version = run('--version').splitlines()[0]
    require(version.replace('·', '-') == REHEARSED_AGENT, 'Unrehearsed Agent version. Review compatibility first.')
    require(playbook_installed(), 'augmentor-playbook skill missing for this profile. '
            'Install it from skills/augmentor-playbook with tools/install_skill.py or the staged install.')
    require_approvals()
    missing = (set(TOOLSETS) | {'kanban', 'delegation'}) - toolsets_state()
    require(not missing, f'Missing CLI toolsets for {PROFILE}: {sorted(missing)}')
    rows = plugin_rows()
    for name in PLUGIN_NAMES:
        row = rows.get(name, {})
        require(row.get('version') == '1.0.0' and row.get('status') == 'enabled',
                f'{name} missing, changed or disabled.')
    shop = Path.home() / 'augmentor-acceptance/shop'
    for name in ('project-context', 'project-flow'):
        spec = json.loads((ACTIVE / 'plugin-data' / name / 'settings.json').read_text(encoding='utf-8-sig'))
        entry = spec['projects']['shop']
        require(Path(entry['root']) == shop == shop.resolve() and entry['board'] == 'augmentor-acceptance',
                'Shop project settings changed. Review before opening chat.')
    emit(f'Opening local operator chat for {PROFILE} at the shop project. Review sharing and cost '
         'before prompts. No automatic approvals.')
    return subprocess.call(cli_command('chat', '--cli', '--skills', 'project-flow:guide',
                                       '--skills', 'augmentor-playbook'), cwd=shop)


def verb_stop(log=None, execute=False):
    health_guards()
    emit('Graceful shutdown checklist (no process is killed):', log)
    emit(' 1. Pause admissions: in the operator chat type /pflow shop pause', log)
    emit(' 2. Wait for in-flight jobs: check the board for running cards', log)
    emit(' 3. Close the operator CLI with /exit (workers keep their own sessions)', log)
    emit(' 4. Messaging gateway: `hermes gateway status`; stop only in a maintenance window', log)
    active = kanban_idle()
    emit((' Boards still active ' + str(active) + '; admissions can be paused but work is not killed.')
         if active else ' All boards idle.', log)
    if execute:
        worker_guard()
        if not ISOLATED:
            confirm_guard('stop')
        require(wait_idle(), 'Refusing shutdown: a board still has running or ready tasks.')
        emit('Quiesced. The messaging gateway service is left running deliberately '
             '(stopping it interrupts unrelated Hermes chats).', log)
    else:
        emit('Dry run: nothing changed. Pass --execute to quiesce after confirming boards are idle.', log)
    return 0


def snapshots():
    if not BACKUP_ROOT.is_dir():
        return []
    return sorted(p for p in BACKUP_ROOT.iterdir()
                  if p.is_dir() and (p / 'MANIFEST.txt').is_file())


def write_manifest(path, entries):
    lines = [f'{rel}:{digest(path / rel)}' for rel in sorted(entries)]
    (path / 'MANIFEST.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def make_snapshot(label):
    BACKUP_ROOT.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime('%Y%m%d-%H%M%S')
    path = BACKUP_ROOT / f'{label}-{stamp}'
    path.mkdir(parents=True, exist_ok=False)
    for sub in [f'plugins/{n}' for n in PLUGIN_NAMES] + [f'plugin-data/{n}' for n in PLUGIN_NAMES]:
        src, dst = ACTIVE / sub, path / 'data' / sub
        if src.is_dir():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns('__pycache__'))
    write_manifest(path / 'data', sorted(p.relative_to(path / 'data').as_posix()
                                         for p in (path / 'data').rglob('*') if p.is_file()))
    state = {
        'created': time.strftime('%Y-%m-%dT%H:%M:%S'),
        'mode': 'isolated-copy' if ISOLATED else 'live',
        'profile': PROFILE,
        'agent_version': run('--version').splitlines()[0],
        'plugins': {n: plugin_rows().get(n, {}) for n in PLUGIN_NAMES},
        'toolsets_cli': sorted(toolsets_state()),
        'approvals_mode': json.loads(run('config', 'get', 'approvals.mode', '--json')),
        'pins': PINS,
    }
    (path / 'state.json').write_text(json.dumps(state, indent=2), encoding='utf-8')
    cfg = ACTIVE / 'config.yaml'
    if cfg.is_file():
        (path / 'config.yaml').write_text(cfg.read_text(encoding='utf-8'), encoding='utf-8')
    return path


def verb_backup(log=None, full=False):
    health_guards()
    check_code()
    snap = make_snapshot('augmentor-snapshot')
    emit(f'Snapshot written: {snap}', log)
    emit('Contains private plugin code+data and config.yaml. Keep it with any later '
         '`hermes backup` archive; do not upload either.', log)
    if full:
        # `hermes backup` archives the live profile regardless of HERMES_HOME, so the full
        # archive path is live-only by design (isolated copies get the snapshot only).
        require(not ISOLATED,
                '`hermes backup` always archives the live profile; the full-archive flag is '
                'refused in isolated-copy mode. The snapshot above is the isolated rollback unit.')
        archive = BACKUP_ROOT / f'hermes-backup-{time.strftime("%Y%m%d-%H%M%S")}.zip'
        run('backup', '-o', str(archive), '-k', '0', '--routines-paused', timeout=900)
        emit(f'Full private archive: {archive} (may include credentials; store locally only, '
             'never upload).', log)
    emit('Rollback: run `augmentor.cmd restore --source <snapshot> --execute` (code+data verified '
         'against release pins) after backing up current settings.', log)
    return 0


def verb_update(log=None, execute=False, archive=None):
    health_guards()
    check_code()
    check = json.loads(run('plugins', 'check-updates', '--json'))
    emit('check-updates (read-only): ' + json.dumps(check)[:900], log)
    if any(k in check for k in ('available', 'updates', 'results')):
        emit('Updates are REPORTED, not applied. Every update is explicit: download the reviewed '
             'release, verify its SHA-256 against versions.json, install with '
             '`hermes plugins install <path>`, re-run this launcher\'s health and the portable '
             'tests, and keep the previous tree for rollback.', log)
    else:
        emit('No plugin update feed reports a newer version.', log)
    emit('Host (Agent/Desktop) updates use the supported Desktop updater only.', log)
    if execute:
        require(archive, 'Pass the reviewed release archive with --archive.')
        src = Path(archive).resolve()
        require(src.is_file(), f'Archive not found: {src}')
        recorded = json.loads((LAUNCHER_DIR / 'versions.json').read_text())['plugins']
        zip_sha = digest(src)
        name = next((n for n, rec in recorded.items() if rec.get('sha256') == zip_sha), None)
        require(name, 'Archive hash is not a recorded release. Refusing update; add the reviewed '
                      'hash to versions.json first.')
        staging_root = LAUNCHER_DIR / 'staging' / f'{name}-{time.strftime("%Y%m%d-%H%M%S")}'
        staging_root.mkdir(parents=True, exist_ok=False)
        import zipfile
        with zipfile.ZipFile(src) as zf:
            zf.extractall(staging_root)
        pkg = staging_root / name.replace('-', '_')
        require(pkg.is_dir(), f'Archive does not contain {name.replace("-", "_")}/.')
        got, count = tree_digest(pkg, 'release')
        require(got == PINS[name],
                f'{name} extracted tree does not match the release pin. Refusing update.')
        emit(f'Verified release archive {src.name} ({count} files, tree digest matches {name} pin).', log)
        confirm_guard('update')
        rollback = make_snapshot('pre-update')
        target = ACTIVE / 'plugins' / name
        staging = ACTIVE / 'plugins' / f'.{name}.new'
        shutil.copytree(pkg, staging, ignore=shutil.ignore_patterns('__pycache__'))
        old = ACTIVE / 'plugins' / f'.{name}.old'
        if target.exists():
            target.rename(old)
        staging.rename(target)
        shutil.rmtree(old, ignore_errors=True)
        check_code()
        emit(f'{name} replaced from the reviewed archive. Rollback tree kept at: {rollback}', log)
    else:
        emit('Dry run: nothing was installed. Pass --execute --archive <reviewed zip> to apply.', log)
    return 0


def verb_plugin_state(verb, log=None, execute=False):
    health_guards()
    rows = plugin_rows()
    for name in PLUGIN_NAMES:
        require(rows.get(name, {}).get('status') in ('enabled', 'disabled'),
                f'{name} missing. Refusing.')
    want = 'disabled' if verb == 'disable' else 'enabled'
    if state_matches(want, rows):
        emit(f'{want} already in effect; repeated `{verb}` is a safe no-op.', log)
        return 0
    if not execute:
        emit(f'Plan (dry run): {verb} project-flow, project-context, redteam-ops and hermes-plus-plus '
             f'(plugins + {PLATFORM} toolsets). Pass --execute with confirmation to apply.', log)
        emit('Only augmentor-owned plugins/toolsets are touched; Hermes core, credentials, '
             'boards, journals and user projects are untouched.', log)
        return 0
    confirm_guard(verb)
    require(wait_idle(), 'Refusing: a board still has running or ready tasks.')
    if verb == 'disable':
        run('tools', 'disable', *list(TOOLSETS), '--platform', PLATFORM)
        for name in PLUGIN_NAMES:
            run('plugins', 'disable', name)
    else:
        for name in PLUGIN_NAMES:
            run('plugins', 'enable', name, '--no-allow-tool-override')
        run('tools', 'enable', *list(TOOLSETS), '--platform', PLATFORM)
    rows = plugin_rows()
    for name in PLUGIN_NAMES:
        require(rows.get(name, {}).get('status') == want,
                f'{name} did not reach {want} ({rows.get(name, {}).get("status")}).')
    toolsets_on = bool(set(TOOLSETS) & toolsets_state())
    require(toolsets_on == (want == 'enabled'), f'Toolset flags did not reach {want}.')
    emit(f'{verb} complete; open a NEW chat and run `augmentor.cmd health` to confirm.', log)
    return 0


def verb_uninstall(log=None, execute=False):
    health_guards()
    check_code()
    rows = plugin_rows()
    require(all(n in rows for n in PLUGIN_NAMES),
            'An augmentor plugin is already absent. Nothing to do.')
    emit('Uninstall plan: remove plugin CODE for project-flow, project-context, redteam-ops and '
         'hermes-plus-plus (`hermes plugins remove`).', log)
    emit('KEPT: plugin-data (journals, checkpoints, context index), the augmentor-acceptance '
         'board, the shop project, Hermes core, all other plugins, credentials and user data.', log)
    disabled = all(rows.get(n, {}).get('status') == 'disabled' for n in PLUGIN_NAMES)
    if not execute:
        if not disabled:
            emit('Note: augmentor plugins are still ENABLED. Safe order: disable first, then '
                 'uninstall, so no chat session keeps loading them.', log)
        emit('Dry run: nothing removed. Take a backup, then pass --execute with '
             f'AUGMENTOR_CONFIRM={CONFIRM_WORD}.', log)
        return 0
    confirm_guard('uninstall')
    require(wait_idle(), 'Refusing: a board still has running or ready tasks.')
    for name in PLUGIN_NAMES:
        run('plugins', 'remove', name)
    rows = plugin_rows()
    for name in PLUGIN_NAMES:
        require(name not in rows, f'{name} still listed after removal.')
    for name in PLUGIN_NAMES:
        require(not (ACTIVE / 'plugins' / name).exists(), f'{name} directory still present.')
    emit('Plugin code removed; plugin-data, boards, the shop project and user data are kept. '
         'The launcher folder %LOCALAPPDATA%\\HermesAugmentor is yours to delete afterwards.', log)
    return 0


def verb_restore(log=None, execute=False, source=None):
    require(source, 'Pass the snapshot directory with --source.')
    snap = Path(source).resolve()
    require((snap / 'data' / 'MANIFEST.txt').is_file() and (snap / 'data').is_dir(),
            f'Not a launcher snapshot: {snap}')
    health_guards()
    snap_state = json.loads((snap / 'state.json').read_text(encoding='utf-8-sig'))
    require(snap_state.get('profile', 'default') == PROFILE,
            f'Snapshot is for {snap_state.get("profile", "default")}, not {PROFILE}; refusing cross-profile restore.')
    if not execute:
        emit(f'Dry run: would copy data/* into {ACTIVE}, verify release pins, and show the '
             'config diff. Pass --execute with confirmation.', log)
        return 0
    confirm_guard('restore')
    want = dict(line.rsplit(':', 1) for line in
                (snap / 'data' / 'MANIFEST.txt').read_text().splitlines() if line)
    got = {rel: digest(snap / 'data' / rel) for rel in want}
    require(got == want, 'Snapshot manifest mismatch; refusing to restore.')
    live_cfg = ACTIVE / 'config.yaml'
    snap_cfg = snap / 'config.yaml'
    if live_cfg.is_file() and snap_cfg.is_file() and \
            live_cfg.read_text(encoding='utf-8') != snap_cfg.read_text(encoding='utf-8'):
        emit('config.yaml differs from the snapshot; NOT overwritten automatically. Review the '
             'diff, then re-register with: hermes plugins enable project-context '
             '--no-allow-tool-override; hermes plugins enable project-flow --no-allow-tool-override; '
             'hermes tools enable project_flow project_context --platform cli', log)
    for sub in [f'plugins/{n}' for n in PLUGIN_NAMES] + [f'plugin-data/{n}' for n in PLUGIN_NAMES]:
        src, dst = snap / 'data' / sub, ACTIVE / sub
        if src.is_dir():
            shutil.copytree(src, dst, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns('__pycache__'))
    check_code()
    emit('Restored code/data verified against the release pins.', log)
    return 0


# ----------------------------------------------------------------- dispatch

def main(argv):
    global REQUESTED_PROFILE
    argv = list(argv)
    if '--profile' in argv:
        i = argv.index('--profile')
        require(len(argv) > i + 1, 'Pass a profile name after --profile.')
        REQUESTED_PROFILE = argv[i + 1]
        del argv[i:i + 2]
    verb = argv[1] if len(argv) > 1 else 'health'
    execute = '--execute' in argv
    archive = source = None
    if '--archive' in argv:
        i = argv.index('--archive')
        archive = argv[i + 1] if len(argv) > i + 1 else None
    if '--source' in argv:
        i = argv.index('--source')
        source = argv[i + 1] if len(argv) > i + 1 else None
    if verb in STATE_CHANGING or verb == 'start':
        worker_guard()
    log = None
    if verb == 'diagnose':
        logs = LAUNCHER_DIR / 'diagnostics'
        logs.mkdir(exist_ok=True)
        stamp = time.strftime('%Y%m%d-%H%M%S')
        path = logs / f'augmentor-diagnostics-{stamp}.log'
        log = path.open('w', encoding='utf-8')
        emit(f'Diagnostics (redacted copy at {path}; keep private)')
    try:
        if verb == 'health':
            return verb_health(log)
        if verb == 'status':
            return verb_status(log)
        if verb == 'diagnose':
            return verb_diagnose(log)
        if verb == 'compat':
            return verb_compat(log)
        if verb == 'codex-check':
            return verb_codex_check(log)
        if verb == 'start':
            return verb_start()
        if verb == 'stop':
            return verb_stop(log, execute)
        if verb == 'backup':
            return verb_backup(log, full='--full' in argv)
        if verb == 'update':
            return verb_update(log, execute, archive)
        if verb in ('disable', 'enable'):
            return verb_plugin_state(verb, log, execute)
        if verb == 'uninstall':
            return verb_uninstall(log, execute)
        if verb == 'restore':
            return verb_restore(log, execute, source)
        raise Stop('Usage: augmentor.cmd health | status | diagnose | compat | start | stop | '
                   'backup | update | disable | enable | uninstall | restore | codex-check')
    finally:
        if log is not None:
            log.close()


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv))
    except Stop as exc:
        print('STOP:', redact(str(exc)), file=sys.stderr)
        sys.exit(2)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print('STOP:', redact(str(exc)), file=sys.stderr)
        sys.exit(2)