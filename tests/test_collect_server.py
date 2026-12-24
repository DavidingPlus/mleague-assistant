import json
import os
import time
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import collect_server


class ServerCollectionTest(unittest.TestCase):
    def test_interrupt_between_renames_recovers_matching_state_on_next_run(self):
        real_run, real_replace = subprocess.run, os.replace
        source = collect_server.ROOT / 'scripts/samples/viewing-2026-12-08-season.json'
        with tempfile.TemporaryDirectory() as temp, patch.object(collect_server, 'DATA', Path(temp)):
            target = Path(temp) / 'viewing.json'
            selected = []

            def run(command, **options):
                if '--output' not in command:
                    return real_run(command, **options)
                if '--state' in command:
                    selected.append(collect_server.read_json(Path(command[command.index('--state') + 1])))
                result = Path(command[command.index('--output') + 1])
                result.mkdir()
                (result / 'viewing.json').write_bytes(source.read_bytes())
                (result / 'replay-state.json').write_text(json.dumps({'batch': len(selected)}), encoding='utf-8')

            def interrupt(src, dest):
                if dest == target:
                    raise InterruptedError()
                real_replace(src, dest)

            with patch.object(subprocess, 'run', side_effect=run):
                collect_server.main()
                original = target.read_bytes()
                with patch.object(os, 'replace', side_effect=interrupt), self.assertRaises(InterruptedError):
                    collect_server.main()
                self.assertEqual(target.read_bytes(), original)
                collect_server.main()
                self.assertEqual([s['batch'] for s in selected], [0, 0])
                self.assertEqual(selected[0], selected[1])
                self.assertEqual(collect_server.read_json(collect_server.matching_state(
                    collect_server.read_json(target)))['batch'], 2)

    def test_failed_first_collection_leaves_no_snapshot(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(collect_server, 'DATA', Path(temp)), \
                 patch.object(collect_server.subprocess, 'run', side_effect=subprocess.CalledProcessError(1, 'collector')):
                with self.assertRaises(subprocess.CalledProcessError):
                    collect_server.main()
            self.assertFalse((Path(temp) / 'viewing.json').exists())

    def test_first_collection_needs_no_previous_snapshot(self):
        source = collect_server.ROOT / 'scripts/samples/viewing-2026-12-08-season.json'
        original = source.read_text(encoding='utf-8')
        real_run = subprocess.run
        with tempfile.TemporaryDirectory() as temp:
            def run(command, **kwargs):
                if '--output' in command:
                    self.assertNotIn('--previous', command)
                    output = Path(command[command.index('--output') + 1])
                    output.mkdir()
                    (output / 'viewing.json').write_text(original, encoding='utf-8')
                else:
                    return real_run(command, **kwargs)
            with patch.object(collect_server, 'DATA', Path(temp)), patch.object(collect_server.subprocess, 'run', side_effect=run):
                collect_server.main()
            self.assertIn('captured_at', json.loads((Path(temp) / 'viewing.json').read_text(encoding='utf-8')))

    def test_collection_lock_rejects_a_second_caller(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / '.collect.lock'
            with collect_server.collection_lock(path):
                with self.assertRaisesRegex(RuntimeError, 'already running'):
                    with collect_server.collection_lock(path):
                        pass
            with collect_server.collection_lock(path):
                pass

    def test_blocked_collection_persists_cooldown_and_prunes_old_reports(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp) / 'diagnostics'
            folder.mkdir()
            old = folder / '20240101T000000000000Z.json'
            old.write_text('{}', encoding='utf-8')
            os.utime(old, (0, 0))

            def fail(command, **kwargs):
                output = Path(command[command.index('--output') + 1])
                output.mkdir()
                (output / 'report.json').write_text(json.dumps({
                    'discovery': {'status': 'blocked'}, 'issues': [{'api_error_code': 8,
                    'error_type': 'DouyuApplicationError', 'message': 'SECRET'}]}), encoding='utf-8')
                raise subprocess.CalledProcessError(1, command)

            with patch.object(collect_server, 'DATA', Path(temp)), patch.object(subprocess, 'run', side_effect=fail) as run:
                with self.assertRaises(subprocess.CalledProcessError):
                    collect_server.main()
                collect_server.main()
                self.assertEqual(run.call_count, 1)
                self.assertFalse(old.exists())
                recent = next(folder.glob('*.json')).read_text(encoding='utf-8')
                self.assertNotIn('SECRET', recent)
                self.assertEqual(json.loads(recent)['errors'], {'8': 1})
                with patch.object(collect_server.time, 'time', return_value=time.time() + 3601):
                    with self.assertRaises(subprocess.CalledProcessError):
                        collect_server.main()
                self.assertEqual(run.call_count, 2)

    def test_successful_collection_validates_and_publishes(self):
        source = collect_server.ROOT / 'scripts/samples/viewing-2026-12-08-season.json'
        original = source.read_text(encoding='utf-8')
        real_run = subprocess.run
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / 'viewing.json'
            target.write_text(original, encoding='utf-8')
            def run(command, **kwargs):
                if '--output' in command:
                    output = Path(command[command.index('--output') + 1])
                    output.mkdir()
                    (output / 'viewing.json').write_text(original, encoding='utf-8')
                else:
                    return real_run(command, **kwargs)
            with patch.object(collect_server, 'DATA', Path(temp)), patch.object(collect_server.subprocess, 'run', side_effect=run):
                collect_server.main()
            self.assertIn('captured_at', json.loads(target.read_text(encoding='utf-8')))

    def test_failed_or_incomplete_collection_keeps_previous_snapshot(self):
        source = collect_server.ROOT / 'scripts/samples/viewing-2026-12-08-season.json'
        original = source.read_text(encoding='utf-8')
        for failure in ('failed', 'incomplete'):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as temp:
                target = Path(temp) / 'viewing.json'
                target.write_text(original, encoding='utf-8')
                def run(command, **kwargs):
                    if failure == 'failed':
                        raise subprocess.CalledProcessError(1, command)
                    output = Path(command[command.index('--output') + 1])
                    output.mkdir()
                    invalid = json.loads(original)
                    invalid['matches'].pop()
                    (output / 'viewing.json').write_text(json.dumps(invalid), encoding='utf-8')
                with patch.object(collect_server, 'DATA', Path(temp)), patch.object(collect_server.subprocess, 'run', side_effect=run):
                    with self.assertRaises((subprocess.CalledProcessError, ValueError)):
                        collect_server.main()
                self.assertEqual(target.read_text(encoding='utf-8'), original)


if __name__ == '__main__':
    unittest.main()
