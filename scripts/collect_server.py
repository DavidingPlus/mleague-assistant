"""Collect a season snapshot and atomically publish it to the persistent data directory."""
from collections import Counter
import json
import os
import shutil
import time
from pathlib import Path
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get('DATA_DIR', ROOT / 'data')).resolve()
COOLDOWN = 3600
MAX_STATE_BYTES = 8 * 1024 * 1024


@contextmanager
def collection_lock(path):
    with path.open('a+b') as lock:
        if os.name == 'nt':
            import msvcrt
            if lock.seek(0, os.SEEK_END) == 0:
                lock.write(b'0')
                lock.flush()
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as error:
                raise RuntimeError('Collection already running') from error
            try:
                yield
            finally:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise RuntimeError('Collection already running') from error
            try:
                yield
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def request_kind(row):
    url = row.get('url', '')
    for key, name in (('/api/mleague/', 'official'), ('/betard/', 'room'), ('authorShowVideoList?', 'archive'),
                      ('getShowReplayList?', 'show'), ('/search/', 'search'), ('/show/', 'watch')):
        if key in url:
            return name
    return 'other'


def record_result(result, status, elapsed):
    """Persist only counts and controlled codes. No raw errors, request URLs or titles."""
    now = datetime.now(timezone.utc)
    folder = DATA / 'diagnostics'
    folder.mkdir(exist_ok=True)
    report = read_json(result / 'report.json') if (result / 'report.json').exists() else {}
    requests = read_json(result / 'requests.json') if (result / 'requests.json').exists() else []
    metrics = report.get('metrics', {})
    if report.get('discovery', {}).get('status') == 'blocked' or any(
            r.get('api_error_code') in (8, 9) or r.get('http_status') in (401, 403, 429) for r in requests):
        (DATA / '.douyu-blocked').touch()
    summary = {'at': now.isoformat(), 'result': status, 'elapsed_ms': round(1000 * elapsed),
               'requests': len(requests), 'request_ms': sum(r.get('elapsed_ms', 0) for r in requests),
               'routes': Counter(map(request_kind, requests)),
               'bytes': sum(r.get('bytes', 0) for r in requests),
               **{key: metrics.get(key) for key in ('cpu_ms', 'peak_rss_kib', 'new_sessions', 'new_videos',
                                                    'added', 'removed', 'published_replays')},
               'discovery': report.get('discovery', {}).get('status'),
               'errors': Counter(str(i.get('api_error_code', i.get('http_status', i['error_type'])))
                                 for i in report.get('issues', [])),
               'failed_requests': Counter(r['error_type'] for r in requests if 'error_type' in r),
               'failed_routes': Counter(request_kind(r) for r in requests if 'error_type' in r),
               'legacy_remaining': metrics.get('legacy_remaining'), 'watch_checks': metrics.get('watch_checks'),
               'link_status': metrics.get('page_statuses'), 'authors': {}}
    for author in read_json(ROOT / 'src/commentators.json'):
        name = author['name']
        rows = [s for s in report.get('sessions', []) if s['author'] == name]
        summary['authors'][name] = {
            'archive_shows': sum(s.get('in_archive', False) for s in rows),
            'sessions': len(rows), 'expected_known': sum(s['expected'] or 0 for s in rows),
            'expected_unknown': sum(s['expected'] is None for s in rows),
            **{key: sum(s[key] for s in rows) for key in ('found', 'verified', 'linked', 'retained')},
            'completeness': Counter(s['completeness'] for s in rows),
            'reasons': Counter(s['reason'] for s in rows),
            'conflicts': Counter(code for s in rows for code in s.get('conflicts', [])),
        }
    path = folder / now.strftime('%Y%m%dT%H%M%S%fZ.json')
    # The temporary directory is private and on the same filesystem as DATA.
    temp = result.parent / 'diagnostic.json'
    temp.write_text(json.dumps(summary, ensure_ascii=False) + '\n', encoding='utf-8')
    os.replace(temp, path)
    used = 0
    for i, file in enumerate(sorted(folder.glob('????????T????????????Z.json'), reverse=True)):
        stat = file.stat()
        used += stat.st_size
        if i >= 500 or used > 4 * 1024 * 1024 or now.timestamp() - stat.st_mtime > 14 * 86400:
            file.unlink()


def matching_state(snapshot):
    # A process may have died between the two atomic renames. Recover the last matching cache.
    if snapshot and snapshot.get('captured_at'):
        for name in ('replay-state.json', '.replay-state.previous.json'):
            path = DATA / name
            try:
                if path.stat().st_size > MAX_STATE_BYTES:
                    continue
                cache = read_json(path)
                if isinstance(cache, dict) and cache.get('snapshot_at') == snapshot['captured_at']:
                    return path
            except (ValueError, OSError):
                continue
    return None


def publish(result):
    target = DATA / 'viewing.json'
    old = read_json(target) if target.exists() else None
    command = [sys.executable, str(ROOT / 'scripts/probe_douyu.py'), '--season', '--output', str(result)]
    state = DATA / 'replay-state.json'
    previous_state = matching_state(old)
    if old is not None:
        command.extend(['--previous', str(target)])
        if previous_state:
            command.extend(['--state', str(previous_state)])
    reviews = DATA / 'replay-reviews.json'
    if reviews.exists():
        command.extend(['--reviews', str(reviews)])
    subprocess.run(command, cwd=ROOT, check=True, timeout=840)
    path = result / 'viewing.json'
    snapshot = read_json(path)
    matches = snapshot.get('matches')
    if (snapshot.get('schema') != 'douyu-link-probe-1' or snapshot.get('collection', {}).get('status') != 'success'
            or not isinstance(matches, list) or not matches):
        raise ValueError('Invalid or empty snapshot')
    ids = {match['id'] for match in matches}
    if len(ids) != len(matches) or (old is not None and snapshot.get('season', {}).get('year') == old.get('season', {}).get('year') and
                                   not {match['id'] for match in old['matches']} <= ids):
        raise ValueError('Snapshot is incomplete or has duplicate matches')
    snapshot['captured_at'] = datetime.now(timezone.utc).isoformat()
    path.write_text(json.dumps(snapshot, ensure_ascii=False) + '\n', encoding='utf-8')
    subprocess.run(['node', '--experimental-strip-types', str(ROOT / 'scripts/validate-snapshot.mjs'), str(path)],
                   cwd=ROOT, check=True, timeout=15)
    cache = result / 'replay-state.json'
    if cache.exists():
        data = read_json(cache)
        data['snapshot_at'] = snapshot['captured_at']
        cache.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        if cache.stat().st_size > MAX_STATE_BYTES:
            raise ValueError('Private replay state exceeds storage limit')
        if previous_state == state:
            saved = result / 'previous.json'
            shutil.copyfile(state, saved)
            os.replace(saved, DATA / '.replay-state.previous.json')
        os.replace(cache, state)
    os.replace(path, target)
    print('Published snapshot:', target, flush=True)


def collect():
    DATA.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.collect-', dir=DATA) as temp:
        result = Path(temp) / 'output'
        started = time.monotonic()
        status = 'failed'
        try:
            publish(result)
            status = 'published'
        finally:
            try:
                record_result(result, status, time.monotonic() - started)
            except (OSError, ValueError, TypeError, KeyError) as error:
                print('Diagnostic unavailable:', type(error).__name__, file=sys.stderr)


def main():
    DATA.mkdir(parents=True, exist_ok=True)
    with collection_lock(DATA / '.collect.lock'):
        marker = DATA / '.douyu-blocked'
        if marker.exists() and time.time() - marker.stat().st_mtime < COOLDOWN:
            print('Skipping collection during Douyu cooldown', flush=True)
            return
        collect()


if __name__ == '__main__':
    main()
