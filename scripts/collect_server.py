"""Collect a season snapshot and atomically publish it to the persistent data directory."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get('DATA_DIR', ROOT / 'data')).resolve()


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


def collect():
    DATA.mkdir(parents=True, exist_ok=True)
    target = DATA / 'viewing.json'
    old = json.loads(target.read_text(encoding='utf-8')) if target.exists() else None
    with tempfile.TemporaryDirectory(prefix='.collect-', dir=DATA) as temp:
        result = Path(temp) / 'output'
        command = [sys.executable, str(ROOT / 'scripts/probe_douyu.py'), '--season', '--output', str(result)]
        if old is not None:
            command.extend(['--previous', str(target)])
        subprocess.run(command, cwd=ROOT, check=True, timeout=840)
        path = result / 'viewing.json'
        snapshot = json.loads(path.read_text(encoding='utf-8'))
        matches = snapshot.get('matches')
        if snapshot.get('schema') != 'douyu-link-probe-1' or snapshot.get('collection', {}).get('status') != 'success' or not isinstance(matches, list) or not matches:
            raise ValueError('Invalid or empty snapshot')
        ids = {match['id'] for match in matches}
        if len(ids) != len(matches) or (old is not None and snapshot.get('season', {}).get('year') == old.get('season', {}).get('year') and
                                       not {match['id'] for match in old['matches']} <= ids):
            raise ValueError('Snapshot is incomplete or has duplicate matches')
        snapshot['captured_at'] = datetime.now(timezone.utc).isoformat()
        path.write_text(json.dumps(snapshot, ensure_ascii=False) + '\n', encoding='utf-8')
        subprocess.run(['node', '--experimental-strip-types', str(ROOT / 'scripts/validate-snapshot.mjs'), str(path)], cwd=ROOT, check=True, timeout=15)
        os.replace(path, target)
        print('Published snapshot:', target, flush=True)


def main():
    DATA.mkdir(parents=True, exist_ok=True)
    with collection_lock(DATA / '.collect.lock'):
        collect()


if __name__ == '__main__':
    main()
