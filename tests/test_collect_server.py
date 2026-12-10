import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import collect_server


class ServerCollectionTest(unittest.TestCase):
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
