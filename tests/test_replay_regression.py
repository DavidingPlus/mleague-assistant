"""Public metadata captured 2026-12-24. The expected order is the independent user audit."""
from contextlib import redirect_stdout
from datetime import date
from io import StringIO
import json
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from scripts import collect_server, probe_douyu as probe
from scripts.replay_coverage import coverage, totals

FIXTURE = Path(__file__).parent / 'fixtures/douyu-20261224.json'
K, Y = '立直解说卡卡', '优衣先辈'
GROUPS = [
    (11, K, 'B', 'Qyz171rZq85MBJj9 0Q8mMYx9XZJ749Ad 0Q8mMYx9X2L749Ad'),
    (11, Y, 'A', 'jwzOvpRGbDqMZVRm 1LDR7Q1JXwm7Jzx8 r90XWgRq4PbMgk25'),
    (17, K, 'A', 'ZB5Kv9OeAPqMa93x 85BAvqGKDYeMG4Lm'),
    (17, Y, 'B', 'XqeO74aA1XnMxywG DrwnvzGZ10n7PNaX yVY8WwG6R0PWLOz9'),
    (18, K, 'B', 'X3JzMaxOrZ17PQro Aox276q2Va2vVz8Z 2V0JMV1Vp557RY5k'),
    (18, Y, 'A', 'Yo4evyGxXY2M8L62 EO0XvNx30qaMDrBd 6Aw87OgOAzD7YGkg'),
    (21, K, 'B', 'a4Jj7lxJqG47Dk01 jNBdvnRr9eZvE2yw 2V0JMV1Vzo47RY5k'),
    (22, K, 'B', 'LDBbMAAN4VBMyJRP aRbBv3wA0kbv6PYV 2Bj8vGAp5jqMObnd'),
    (14, K, 'B', '2V0JMV1V5rD7RY5k kDe0W2kmYgPvA4Bz a4Jj7lxJEx57Dk01'),
    (15, K, 'B', '85BAvqGKg3yMG4Lm DrwnvzGZrkm7PNaX yVY8WwG621BWLOz9 brN0MmR403ZWpyxA'),
    (14, Y, 'B', 'a4Jj7lxJKmj7Dk01 yVY8WwG6VdLWLOz9 aRbBv3wPBxYv6PYV'),
    (15, Y, 'B', '0Q8mMYx9me5749Ad Qyz171rZNpBMBJj9 NbwE7ZxJ4ykWn5Zz'),
]
PENDING = 'DO84vrGKD197edGr 4xq3WDAp4xNvLGNz Qyz171rDw1JMBJj9 Bjq4MeKlDPQv5Ea8 jNBdvnR8pYJvE2yw'.split()


class RecordedReplayTest(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(FIXTURE.read_text(encoding='utf-8'))
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.calls = []

    def collect(self, failure=None, **options):
        data = self.data

        def get(capture, url, as_json=True):
            self.calls.append(url)
            capture.requests.append({'url': url, 'requested_at': '2026-12-24T09:52:05Z'})
            if failure and failure in url:
                raise TimeoutError('PRIVATE_ERROR')
            key = urlsplit(url).path.split('/')[-1]
            query = parse_qs(urlsplit(url).query)
            if url == probe.OFFICIAL:
                return data['official']
            if '/betard/' in url:
                return {'room': data['rooms'][key]}
            if key == 'authorShowVideoList':
                return {'data': {'list': data['archive'][query['up_id'][0]] if query['page'] == ['1'] else []}}
            if key == 'getShowReplayList':
                return {'data': data['shows'][query['vid'][0]]}
            if key == 'searchVideo':
                up = next(r['up_id'] for r in data['rooms'].values() if r['nickname'] == query['kw'][0])
                return {'data': {'relateVideo': data['search'][up] if query['page'] == ['1'] else []}}
            if '/show/' in url:
                page = data['pages'][key]
                return '<title>' + page['title'] + '-斗鱼视频</title><script>window.$DATA={DATA:{content: ' + json.dumps(page) + '},omnVideo: []}</script>'
            raise AssertionError(url)

        args = SimpleNamespace(date=date(2026, 12, 24), output=self.root, offline=False, season=True, **options)
        with patch.object(probe.Capture, 'get', get), redirect_stdout(StringIO()):
            self.assertEqual(probe.run(args), 0)
        return [json.loads((self.root / name).read_text(encoding='utf-8')) for name in ('viewing.json', 'report.json')]

    def test_recorded_groups(self):
        snapshot, report = self.collect()
        self.assertEqual(len(snapshot['resources']), 36)
        self.assertEqual(report['metrics']['unlinked'], 5)
        self.assertEqual(report['metrics']['rejected'], 7)
        for day, author, table, expected in GROUPS:
            ids = [m['id'] for m in snapshot['matches'] if m['date'] == f'2026-12-{day}' and m['table'] == table]
            self.assertEqual(len(ids), 2)
            parts = [r for r in snapshot['resources'] if r['author'] == author and r['match_ids'] == ids]
            self.assertEqual([r['id'] for r in parts], expected.split())
            for part in parts:
                page = self.data['pages'][part['id']]
                self.assertEqual(part['start_time'], page['start_time'])
                self.assertEqual(str(part['show_id']), str(page['show_id']))
                self.assertEqual(part['granularity'], 'recording_part')
        sessions = report['sessions']
        self.assertCountEqual([vid for s in sessions if s['confidence'] == 'high' for vid in s['ids']], PENDING)
        self.assertEqual(sum(s['confidence'] == 'non_target' for s in sessions), 3)
        self.assertEqual(sum(s['verified'] for s in sessions), 41)
        self.assertEqual(sum(s['completeness'] == 'complete' for s in sessions), 14)
        for forbidden in ['决赛', '双倍', '蜜瓜', 'rank', 'point', 'title']:
            self.assertNotIn(forbidden, json.dumps([snapshot, report], ensure_ascii=False))

    def test_private_completed_game_matrix_does_not_count_candidates_or_future_games(self):
        for game in self.data['official']['games']:
            game['complete'] = True
        snapshot, _ = self.collect(search_pages=0)
        self.assertFalse(any('searchVideo' in url for url in self.calls))
        state = json.loads((self.root / 'replay-state.json').read_text(encoding='utf-8'))
        snapshot['captured_at'] = state['snapshot_at'] = '2026-12-24T00:00:00Z'
        self.assertNotIn('completed_match_ids', snapshot)
        rows = coverage(snapshot, state)
        stats = totals(rows)
        self.assertEqual(stats[Y]['pending'], 5)
        self.assertEqual(stats[K]['confirmed'] + stats[Y]['confirmed'], 36)
        self.assertEqual(sum(r['status'] == 'complete' for r in rows), 12)
        self.assertEqual(len({(r['date'], r['table'], r['author']) for r in rows}), 42)
        state['completed_match_ids'] = []
        self.assertEqual(coverage(snapshot, state), [])
        state['snapshot_at'] = 'other'
        with self.assertRaises(ValueError):
            coverage(snapshot, state)

    def test_migration_and_incremental_retry_without_whole_season_rechecks(self):
        data, _ = self.collect()
        legacy = self.root / 'old.json'
        data.update(self.data['baseline'])
        self.assertEqual(len(data['resources']), 23)
        for _, _, _, expected in GROUPS[:8]:
            group = [p['id'] for p in data['resources'] if p['id'] in expected.split()]
            self.assertCountEqual(group, expected.split())
            self.assertNotEqual(group, expected.split())
        legacy.write_text(json.dumps(data), encoding='utf-8')
        failed = GROUPS[0][-1].split()[0]
        migrated, report = self.collect(previous=legacy, failure='/show/' + failed)
        self.assertEqual(len(migrated['resources']), 36)
        self.assertEqual(report['metrics']['legacy_remaining'], 1)
        self.assertEqual(report['collection']['warning_count'], 1)
        self.assertNotIn('PRIVATE_ERROR', json.dumps(report))
        self.calls.clear()
        state = self.root / 'replay-state.json'
        cache = json.loads(state.read_text(encoding='utf-8'))
        cache['videos'][failed]['attempt_at'] = 0
        state.write_text(json.dumps(cache), encoding='utf-8')
        resumed, report = self.collect(previous=self.root / 'viewing.json', state=state)
        self.assertEqual(report['metrics']['watch_checks'], 1)
        self.assertEqual(report['metrics']['legacy_remaining'], 0)
        self.assertEqual([p['id'] for p in resumed['resources'] if p['show_id'] ==
                          str(self.data['pages'][failed]['show_id'])], GROUPS[0][-1].split())
        self.assertFalse(any('searchVideo' in url for url in self.calls))

    def test_archive_alone_can_publish_after_supplementary_search_failure(self):
        data, report = self.collect(failure='searchVideo')
        self.assertEqual(len(data['resources']), 36)
        self.assertEqual(report['collection']['warning_count'], 3)
        self.assertEqual(report['metrics']['watch_checks'], 41)

    def test_server_publishes_partial_success_and_validates_before_replacement(self):
        # Replay real metadata locally, simulate one failed page, run the actual Node validator.
        real_run = subprocess.run
        data_dir = self.root / 'server'
        bad = False

        def run(command, **kwargs):
            if '--output' not in command:
                return real_run(command, capture_output=True, **kwargs)
            result = Path(command[command.index('--output') + 1])
            result.mkdir()
            data, _ = self.collect(failure='/show/' + GROUPS[0][-1].split()[0])
            for file in ['viewing.json', 'report.json', 'replay-state.json']:
                shutil.copyfile(self.root / file, result / file)
            if bad:
                data['resources'][0]['start_time'] = 'bad'
                (result / 'viewing.json').write_text(json.dumps(data), encoding='utf-8')

        with patch.object(collect_server, 'DATA', data_dir), patch.object(subprocess, 'run', side_effect=run):
            collect_server.main()
            published = (data_dir / 'viewing.json').read_bytes()
            self.assertEqual(len(json.loads(published)['resources']), 35)
            self.assertEqual(json.loads(published)['collection']['warning_count'], 1)
            state = (data_dir / 'replay-state.json').read_bytes()
            self.assertEqual(json.loads(state)['snapshot_at'], json.loads(published)['captured_at'])
            bad = True
            with self.assertRaises(subprocess.CalledProcessError):
                collect_server.main()
            self.assertEqual((data_dir / 'viewing.json').read_bytes(), published)
            self.assertEqual((data_dir / 'replay-state.json').read_bytes(), state)
            logs = [json.loads(p.read_text(encoding='utf-8')) for p in (data_dir / 'diagnostics').glob('*.json')]
            self.assertCountEqual([log['result'] for log in logs], ['published', 'failed'])
            self.assertEqual(logs[0]['authors'][Y]['sessions'], 8)
            for word in ['蜜瓜', 'PRIVATE_ERROR', 'https:', 'title', 'rank', 'point']:
                self.assertNotIn(word, json.dumps(logs, ensure_ascii=False))
