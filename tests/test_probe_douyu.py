"""Offline regression checks for match identity and spoiler-safe discovery output."""

import argparse
from contextlib import redirect_stdout
from datetime import date
from io import BytesIO, StringIO
import json
import ssl
import sys
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from scripts.probe_douyu import Capture, CollectionTimeout, DouyuApplicationError, OFFICIAL, SEARCH, SEARCH_DELAY_SECONDS, associate, identity, match_rows, merge_replays, run, tls_context


def watch_fixture(vid, title, sid=123):
    content = {'hash_id': vid, 'title': title, 'author': 'Commentator', 'room_id': 12,
               'up_id': 'author', 'show_id': sid, 'is_replay': '12'}
    return '<script>window.$DATA={DATA:{content: ' + json.dumps(content) + '}}</script>'


def official_fixture():
    games = []
    for day in (7, 8):
        for desk in (0, 1):
            for number in (1, 2):
                games.append({'id': f'{day}-{desk}-{number}', 'date': f'2026-12-{day:02d}T10:00:00Z',
                    'desk': desk, 'no': number, 'complete': True, 'players': [
                        {'teamId': f'T{desk}{n}', 'team': f'Team{desk}{n}', 'slug': f'team{desk}{n}',
                         'playerId': f'P{desk}{n}', 'name': f'Player{desk}{n}', 'rank': n, 'point': 99.9}
                        for n in reversed(range(4))]})
    return {'games': games, 'season': {'year': 2026}, 'mode': 'api', 'stale': False,
            'fetchedAt': '2026-12-08T01:00:00Z'}


class DouyuProbeTest(unittest.TestCase):
    def test_windows_invalid_certificate_store_uses_verified_ca_bundle(self):
        tls_context.cache_clear()
        self.addCleanup(tls_context.cache_clear)
        verified_context = object()
        with patch('scripts.probe_douyu.sys.platform', 'win32'), \
             patch.dict(sys.modules, {'certifi': SimpleNamespace(where=lambda: 'trusted-ca.pem')}), \
             patch('scripts.probe_douyu.ssl.create_default_context', side_effect=[ssl.SSLError('bad store'), verified_context]) as create:
            self.assertIs(tls_context(), verified_context)
            self.assertEqual(create.call_args_list[1].kwargs, {'cafile': 'trusted-ca.pem'})

    def test_budget_exhaustion_prevents_an_upstream_request(self):
        with tempfile.TemporaryDirectory() as directory:
            capture = Capture(Path(directory), deadline=0)
            with patch('scripts.probe_douyu.urlopen') as request:
                with self.assertRaises(CollectionTimeout):
                    capture.get(OFFICIAL)
                request.assert_not_called()

    def test_budget_skipped_show_is_due_on_next_batch(self):
        def reply(payload):
            response = BytesIO(json.dumps(payload).encode())
            response.status = 200
            return response
        with tempfile.TemporaryDirectory() as folder:
            args = argparse.Namespace(date=date(2026, 12, 8), output=folder, offline=False, request_budget=3,
                                      search_pages=0, request_interval_ms=1500)
            room = {'room': {'nickname': 'Commentator', 'up_id': 'author'}}
            entry = {'show_id': 42, 'time': '2026-12-07', 'title': 'ML白桌', 're_num': 2,
                     'video_list': [{'hash_id': 'v1', 'author': 'Commentator'}]}
            archive = {'data': {'list': [entry]}}
            with patch('scripts.probe_douyu.urlopen', side_effect=list(map(reply, [official_fixture(), room, archive]))), \
                    patch('scripts.probe_douyu.time.sleep') as sleep, redirect_stdout(StringIO()):
                self.assertEqual(run(args), 0)
                self.assertEqual([c.args[0] for c in sleep.call_args_list], [1.5] * 3)
            args.state = Path(folder, 'replay-state.json')
            args.previous = Path(folder, 'viewing.json')
            self.assertNotIn('lookup_at', json.loads(args.state.read_text())['sessions']['12/42'])
            args.request_budget = 4
            rows = {'data': {'list': [{'hash_id': 'v2', 'nickname': 'Commentator', 'show_id': 42}]}}
            with patch('scripts.probe_douyu.urlopen', side_effect=list(map(reply, [official_fixture(), room, archive, rows]))) as requests, \
                    patch('scripts.probe_douyu.time.sleep'), redirect_stdout(StringIO()):
                self.assertEqual(run(args), 0)
                self.assertIn('getShowReplayList?', requests.call_args.args[0].full_url)
            resumed = json.loads(args.state.read_text())
            self.assertIn('v2', resumed['videos'])
            self.assertNotIn('attempt_at', resumed['videos']['v2'])

    def setUp(self):
        config = patch('scripts.probe_douyu.COMMENTATORS', [{'name': 'Commentator', 'room_id': '12'}])
        config.start()
        self.addCleanup(config.stop)
        self.matches = match_rows(official_fixture(), date(2026, 12, 8))
        self.teams = list({p['team_id']: p for m in self.matches for p in m['players']}.values())

    def test_utc_midnight_uses_japanese_match_date_and_removes_scores(self):
        data = official_fixture()
        data['games'][0]['date'] = '2026-12-06T15:00:00Z'
        rows = match_rows(data, date(2026, 12, 8))
        self.assertEqual(rows[0]['date'], '2026-12-07')
        self.assertEqual([p['team_id'] for p in rows[0]['players']], ['T00', 'T01', 'T02', 'T03'])
        self.assertNotIn('rank', json.dumps(rows))
        self.assertNotIn('point', json.dumps(rows))

    def test_full_season_retains_early_games_outside_the_reference_window(self):
        source = official_fixture()
        source['games'][0]['date'] = '2026-09-13T15:00:00Z'
        self.assertEqual(len(match_rows(source, date(2026, 12, 8))), 7)
        full = match_rows(source, date(2026, 12, 8), full_season=True)
        self.assertEqual(len(full), 8)
        self.assertEqual(full[0]['date'], '2026-09-14')

    def test_future_unassigned_playoffs_appear_when_the_teams_are_announced(self):
        source = official_fixture()
        today = date(2026, 12, 8)
        before = match_rows(source, today, True)
        game = dict(source['games'][0], id='playoff', date='2027-03-08T10:00:00Z',
                    players=[], complete=False)
        source['games'].append(game)
        self.assertEqual(match_rows(source, today, True), before)
        game['players'] = source['games'][0]['players']
        self.assertEqual(match_rows(source, today, True)[-1]['id'], 'playoff')

    def test_malformed_or_current_games_still_fail_closed(self):
        source = official_fixture()
        today = date(2026, 12, 8)
        game = dict(source['games'][0], id='empty', date='2027-03-08T10:00:00Z',
                    players=[], complete=False)
        for change in ({'date': '2026-12-08T10:00:00Z'}, {'date': '2026-12-07T10:00:00Z'},
                       {'complete': True}, {'complete': None}, {'desk': 2}, {'no': 3},
                       {'players': source['games'][0]['players'][:3]}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                match_rows({'games': source['games'] + [{**game, **change}]}, today, True)

    def test_previous_replays_survive_incremental_updates_without_stale_live_or_other_authors(self):
        replay = {'id': 'part1', 'kind': 'replay', 'url': 'https://v.douyu.com/show/part1',
                  'author': 'Commentator', 'status': 'table_metadata', 'granularity': 'recording_part',
                  'match_ids': ['7-0-1', '7-0-2'], 'page_status': 'metadata_consistent', 'title': 'SECRET_RESULT'}
        old = {'schema': 'douyu-link-probe-1', 'collection': {'status': 'success'}, 'resources': [replay,
               {**replay, 'id': 'other', 'author': '立直猫头鹰'}, {**replay, 'id': 'live', 'kind': 'live'},
               {**replay, 'id': 'bad', 'url': 'javascript:alert(1)'}]}
        merged = merge_replays(old, [], [], self.matches)
        self.assertEqual([r['id'] for r in merged], ['part1'])
        self.assertNotIn('SECRET_RESULT', json.dumps(merged))
        self.assertEqual(merge_replays(old, [], [{**replay, 'page_status': 'identity_unconfirmed'}], self.matches), [])
        old['collection']['status'] = 'failed'
        with self.assertRaises(ValueError):
            merge_replays(old, [], [], self.matches)

    def test_snapshot_ignores_collection_times_but_preserves_data_changes(self):
        source = official_fixture()
        captured_at = '2026-12-08T02:00:00Z'

        def init(capture, directory, offline=False):
            capture.directory, capture.offline = directory, offline
            capture.requests = [{'requested_at': captured_at}]

        def get(capture, url, as_json=True):
            title = '2026-12-7 M联赛 A桌'
            if url == OFFICIAL:
                return source
            if '/betard/' in url:
                return {'room': {'room_name': '2026-12-8 M联赛 A桌', 'nickname': 'Commentator', 'up_id': 'author',
                                 'show_status': 1, 'videoLoop': 0}}
            if '/searchVideo?' in url:
                return {'data': {'relateVideo': [{'hashId': 'part1', 'roomId': 12,
                                                'owner': 'Commentator', 'title': title}]}}
            if '/show/' in url:
                return watch_fixture(url.rsplit('/', 1)[-1], title)
            return {'data': {'list': [], 'relateVideo': []}}

        with tempfile.TemporaryDirectory() as directory:
            args = argparse.Namespace(date=date(2026, 12, 8), output=directory, offline=False)
            snapshot_path = Path(directory) / 'viewing.json'
            with patch.object(Capture, '__init__', init), patch.object(Capture, 'get', get), redirect_stdout(StringIO()):
                self.assertEqual(run(args), 0)
                original = snapshot_path.read_bytes()
                self.assertNotIn('captured_at', json.loads(original))
                self.assertNotIn('source_fetched_at', json.loads(original))
                args.previous = str(snapshot_path)
                captured_at = '2026-12-08T02:10:00Z'
                source['fetchedAt'] = '2026-12-08T02:05:00Z'
                self.assertEqual(run(args), 0)
                self.assertEqual(snapshot_path.read_bytes(), original)
                report = json.loads(Path(directory, 'report.json').read_text(encoding='utf-8'))
                self.assertEqual(report['captured_at'], captured_at)
                self.assertEqual(report['source_fetched_at'], source['fetchedAt'])
                self.assertEqual(report['metrics']['official_snapshot_age_seconds'], 300)
                source['games'][0]['players'][0]['name'] = 'Updated lineup'
                self.assertEqual(run(args), 0)
                updated = json.loads(snapshot_path.read_bytes())
                self.assertNotEqual(snapshot_path.read_bytes(), original)
                self.assertTrue(any(p['name'] == 'Updated lineup' for m in updated['matches'] for p in m['players']))

    def test_request_timestamp_formats_preserve_japanese_day_and_snapshot_age(self):
        source = official_fixture()
        source['fetchedAt'] = '2026-12-07T15:00:00Z'

        def get(capture, url, as_json=True):
            if url == OFFICIAL:
                return source
            if '/betard/' in url:
                return {'room': {'room_name': 'M联赛 A桌', 'nickname': 'Commentator', 'up_id': 'author',
                                 'show_status': 1, 'videoLoop': 0}}
            return {'data': {'list': [], 'relateVideo': []}}

        for timestamp in ('2026-12-07T15:05:00Z', '2026-12-07T15:05:00+00:00',
                          '2026-12-08T00:05:00+09:00'):
            with self.subTest(timestamp=timestamp), tempfile.TemporaryDirectory() as directory:
                def init(capture, directory, offline=False):
                    capture.directory, capture.offline = directory, offline
                    capture.requests = [{'requested_at': timestamp}]

                args = argparse.Namespace(date=date(2026, 12, 8), output=directory, offline=False)
                with patch.object(Capture, '__init__', init), patch.object(Capture, 'get', get), redirect_stdout(StringIO()):
                    self.assertEqual(run(args), 0)
                sample = json.loads(Path(directory, 'viewing.json').read_text(encoding='utf-8'))
                report = json.loads(Path(directory, 'report.json').read_text(encoding='utf-8'))
                live = next(r for r in sample['resources'] if r['kind'] == 'live')
                self.assertEqual(live['evidence']['dates'], ['2026-12-08'])
                self.assertEqual(live['evidence']['date_basis'], 'live_observation')
                self.assertEqual(live['match_ids'], ['8-0-1', '8-0-2'])
                self.assertEqual(report['metrics']['official_snapshot_age_seconds'], 300)
                self.assertEqual(report['captured_at'], timestamp)

    def test_archive_pagination_reaches_season_start_and_stops_on_repeated_pages(self):
        source = official_fixture()
        source['games'] += [{**g, 'id': 'early-' + g['id'], 'date': '2026-09-13T15:00:00Z'} for g in source['games'][:2]]
        pages, checked = [], []
        titles = {'late': '2026-12-7 M联赛 A桌', 'early': '2026-09-14 M联赛 A桌'}
        def get(capture, url, as_json=True):
            if url == OFFICIAL:
                return source
            if '/betard/' in url:
                return {'room': {'nickname': 'Commentator', 'up_id': 'author', 'show_status': 0}}
            if '/searchVideo?' in url:
                return {'data': {'list': [], 'relateVideo': []}}
            if '/authorShowVideoList?' in url:
                page = int(url.split('page=')[1].split('&')[0])
                pages.append(page)
                key = 'late' if page == 1 else 'early'
                return {'data': {'list': [{'time': titles[key].split(' M')[0], 'video_list': [
                    {'hash_id': key, 'author': 'Commentator', 'title': titles[key]}]}]}}
            if '/show/' in url:
                checked.append(url.rsplit('/', 1)[1])
                return watch_fixture(checked[-1], titles[checked[-1]], 1 if checked[-1] == 'early' else 2)
            raise AssertionError(url)
        def init(capture, directory, offline=False):
            capture.directory, capture.offline = directory, offline
            capture.requests = [{'requested_at': '2026-12-08T02:00:00Z'}]
        with tempfile.TemporaryDirectory() as directory:
            args = argparse.Namespace(date=date(2026, 12, 8), output=directory, offline=False,
                                      season=True, history_pages=12, max_page_checks=600, previous=None)
            with patch.object(Capture, '__init__', init), patch.object(Capture, 'get', get), redirect_stdout(StringIO()):
                self.assertEqual(run(args), 0)
            sample = json.loads((Path(directory) / 'viewing.json').read_text(encoding='utf-8'))
            self.assertEqual(pages, [1, 2, 3])
            self.assertEqual(len(sample['matches']), 10)
            self.assertEqual({r['id'] for r in sample['resources']}, {'early', 'late'})
            prior = {**sample, 'resources': [r for r in sample['resources'] if r['id'] == 'late']}
            Path(directory, 'prior.json').write_text(json.dumps(prior), encoding='utf-8')
            args.previous = str(Path(directory, 'prior.json'))
            args.max_page_checks = 1
            checked.clear()
            with patch.object(Capture, '__init__', init), patch.object(Capture, 'get', get), redirect_stdout(StringIO()):
                self.assertEqual(run(args), 0)
            updated = json.loads((Path(directory) / 'viewing.json').read_text(encoding='utf-8'))
            self.assertEqual(checked, ['early'])
            self.assertEqual({r['id'] for r in updated['resources']}, {'early', 'late'})

    def test_recording_hour_and_anchor_nickname_are_not_match_numbers(self):
        result = identity('【2026-12-4 21点场】A2哥：M联赛 A桌', 2026, self.teams)
        self.assertEqual(result['dates'], ['2026-12-04'])
        self.assertEqual(result['tables'], ['A'])
        self.assertEqual(result['rounds'], [])
        self.assertEqual(identity('M联赛 1/5 B桌', 2026, self.teams)['dates'], ['2027-01-05'])
        self.assertFalse(identity('FM联赛FPP第八周周决赛', 2026, self.teams)['event_named'])

    def test_date_and_table_without_event_evidence_remain_candidates(self):
        evidence = identity('2026-12-7 A桌，其他比赛', 2026, self.teams)
        status, ids = associate(evidence, self.matches)
        self.assertEqual(status, 'candidate_only')
        self.assertEqual(len(ids), 2)

    def test_white_black_and_event_only_feeds_keep_their_actual_scope(self):
        for label, table in [('白桌', 'A'), ('黑桌', 'B'), ('黒卓', 'B')]:
            evidence = identity('2026-12-7 M.League ' + label, 2026, self.teams)
            self.assertEqual(evidence['tables'], [table])
            self.assertEqual(associate(evidence, self.matches)[0], 'table_metadata')
        for label in ['双屏', '官方直播']:
            status, ids = associate(identity('2026-12-7 MLeague ' + label, 2026, self.teams), self.matches)
            self.assertEqual(status, 'event_metadata')
            self.assertEqual(len(ids), 4)
        conflicting = identity('2026-12-7 MLeague 白桌 B桌', 2026, self.teams)
        self.assertEqual(associate(conflicting, self.matches), ('insufficient_identity', []))

    def test_four_team_names_confirm_a_table_but_not_a_single_match(self):
        evidence = identity('2026-12-7 A桌 Team00 Team01 Team02 Team03', 2026, self.teams)
        status, ids = associate(evidence, self.matches)
        self.assertEqual(status, 'table_metadata')
        self.assertEqual(ids, ['7-0-1', '7-0-2'])
        evidence['rounds'] = [2]
        self.assertEqual(associate(evidence, self.matches), ('match_metadata', ['7-0-2']))

    def test_conflicting_table_teams_and_multiple_dates_do_not_match(self):
        evidence = identity('2026-12-7 B桌 Team00 Team01 Team02 Team03', 2026, self.teams)
        self.assertEqual(associate(evidence, self.matches), ('identity_conflict', []))
        evidence = identity('2026-12-7 2026-12-8 M联赛 A桌', 2026, self.teams)
        self.assertEqual(associate(evidence, self.matches), ('insufficient_identity', []))
        self.assertEqual(associate(identity('M联赛 A桌', 2026, self.teams), self.matches), ('insufficient_identity', []))

    def test_media_and_untrusted_watch_urls_are_blocked(self):
        with tempfile.TemporaryDirectory() as directory:
            capture = Capture(Path(directory))
            for url in ['https://www.douyu.com/lapi/live/getH5Play/1',
                        'https://v.douyu.com/stream/a.m3u8', 'https://example.com/show/a']:
                with self.assertRaises(ValueError):
                    capture.get(url)

    def test_http_200_application_error_is_not_a_successful_search(self):
        response = BytesIO(b'{"error":1,"msg":"kw cannot be empty","data":{}}')
        response.status = 200
        with tempfile.TemporaryDirectory() as directory:
            capture = Capture(Path(directory))
            with patch('scripts.probe_douyu.urlopen', return_value=response), patch('scripts.probe_douyu.time.sleep'):
                with self.assertRaisesRegex(ValueError, 'application error 1: kw cannot be empty'):
                    capture.get('https://www.douyu.com/japi/search/api/searchVideo?kw=A')
            self.assertEqual(capture.requests[0]['http_status'], 200)
            self.assertEqual(capture.requests[0]['api_error_code'], 1)
            saved = json.loads((Path(directory) / 'requests.json').read_text(encoding='utf-8'))
            self.assertEqual(saved[0]['api_error_code'], 1)

    def test_search_spacing_and_anonymous_device_headers_are_scoped_and_stable(self):
        responses = [BytesIO(b'{"error":0,"data":{}}') for _ in range(3)]
        for response in responses:
            response.status = 200
        with tempfile.TemporaryDirectory() as directory:
            capture = Capture(Path(directory))
            with patch('scripts.probe_douyu.urlopen', side_effect=responses) as fetch, patch('scripts.probe_douyu.time.sleep') as sleep:
                capture.get(SEARCH + 'searchShow?kw=A')
                capture.get(SEARCH + 'searchVideo?kw=A')
                capture.get(OFFICIAL)
            first, second, official = [call.args[0] for call in fetch.call_args_list]
            cookie = first.get_header('Cookie')
            self.assertEqual(cookie, f'dy_did={capture.device_id};acf_did={capture.device_id}')
            self.assertEqual(second.get_header('Cookie'), cookie)
            self.assertIsNone(official.get_header('Cookie'))
            self.assertIn('Chrome/', first.get_header('User-agent'))
            self.assertEqual([call.args[0] for call in sleep.call_args_list],
                             [SEARCH_DELAY_SECONDS, SEARCH_DELAY_SECONDS, .3])
            self.assertNotIn(cookie, (Path(directory) / 'requests.json').read_text(encoding='utf-8'))

    def test_search_block_stops_remaining_searches_and_keeps_diagnostic_artifacts(self):
        for code in (8, 9, 429):
            with self.subTest(code=code), tempfile.TemporaryDirectory() as directory:
                official = BytesIO(json.dumps(official_fixture()).encode())
                official.status = 200
                room = BytesIO(b'{"room":{}}')
                room.status = 200
                blocked = BytesIO(json.dumps({'error': code, 'msg': 'Search blocked', 'data': {}}).encode())
                blocked.status = 200
                if code == 429:
                    blocked = HTTPError(SEARCH + 'searchShow', 429, 'Too Many Requests', {}, None)
                args = argparse.Namespace(date=date(2026, 12, 8), output=directory, offline=False)
                with patch('scripts.probe_douyu.urlopen', side_effect=[official, room, blocked]) as fetch, \
                        patch('scripts.probe_douyu.time.sleep'), redirect_stdout(StringIO()):
                    self.assertEqual(run(args), 1)
                self.assertEqual(fetch.call_count, 3)
                report = json.loads((Path(directory) / 'report.json').read_text(encoding='utf-8'))
                self.assertEqual(report['discovery'], {'status': 'blocked', 'skipped_searches': 0})
                self.assertEqual(report['validation']['status'], 'blocked')
                self.assertEqual(report['collection']['status'], 'failed')
                self.assertEqual(len(report['issues']), 1)
                if code != 429:
                    self.assertEqual(report['issues'][0]['api_error_code'], code)
                self.assertEqual(report['metrics']['discovered_videos'], 0)
                self.assertEqual(len(report['resources']), 0)
                self.assertIn('zero discoveries do not mean no resources exist',
                              (Path(directory) / 'summary.md').read_text(encoding='utf-8'))
                sample = json.loads((Path(directory) / 'viewing.json').read_text(encoding='utf-8'))
                self.assertEqual(len(sample['matches']), 8)
                self.assertEqual(sample['resources'], [])

    def test_blocked_show_list_stops_search_and_watch_pages_without_retries(self):
        def response(value):
            body = BytesIO(json.dumps(value).encode())
            body.status = 200
            return body

        with tempfile.TemporaryDirectory() as directory:
            args = argparse.Namespace(date=date(2026, 12, 8), output=directory, offline=False, retries=2)
            replies = [response(official_fixture()), response({'room': {'nickname': 'Commentator', 'up_id': 'up'}}),
                       response({'data': {'list': [{'show_id': 42, 'time': '2026-12-07', 're_num': 2,
                                'title': 'ML白桌', 'video_list': [{'hash_id': 'a', 'author': 'Commentator'}]}]}}),
                       response({'error': 8, 'msg': 'SECRET_ERROR'})]
            with patch('scripts.probe_douyu.urlopen', side_effect=replies) as network, \
                    patch('scripts.probe_douyu.time.sleep'), redirect_stdout(StringIO()):
                self.assertEqual(run(args), 1)
            self.assertEqual(network.call_count, 4)
            result = json.loads((Path(directory) / 'report.json').read_text(encoding='utf-8'))
            self.assertEqual(result['discovery'], {'status': 'blocked', 'skipped_searches': 1})
            self.assertEqual(result['metrics']['watch_checks'], 0)
            self.assertNotIn('SECRET_ERROR', json.dumps(result))

    def test_one_retry_after_timeout_is_counted_and_respects_budget(self):
        def response(value):
            body = BytesIO(json.dumps(value).encode())
            body.status = 200
            return body

        with tempfile.TemporaryDirectory() as directory:
            args = argparse.Namespace(date=date(2026, 12, 8), output=directory, offline=False,
                                      retries=1, timeout=6, request_budget=4)
            replies = [response(official_fixture()), TimeoutError(),
                       response({'room': {'nickname': 'Commentator', 'up_id': 'up'}}),
                       response({'data': {'list': []}})]
            with patch('scripts.probe_douyu.urlopen', side_effect=replies) as network, \
                    patch('scripts.probe_douyu.time.sleep'), redirect_stdout(StringIO()):
                self.assertEqual(run(args), 0)
            self.assertEqual(network.call_count, 4)
            self.assertEqual(network.call_args.kwargs['timeout'], 6)
            report = json.loads((Path(directory) / 'report.json').read_text(encoding='utf-8'))
            self.assertEqual(report['metrics']['request_count'], 4)
            self.assertEqual(report['discovery']['status'], 'budget')
            self.assertEqual(report['collection']['warning_count'], 1)

    def test_collection_success_is_independent_of_coverage_and_supplementary_warnings(self):
        title = '2026-12-7 B桌 Team10 Team11 Team12 Team13'
        cases = [
            ('offline rooms', None, 0, 0),
            ('video search', 'searchVideo?', 0, 1),
            ('room metadata', '/betard/', 1, 1),
            ('author replays', '/authorShowVideoList?', 1, 1),
            ('watch page', '/show/', 0, 1),
            ('search block', 'searchVideo?', 1, 9),
        ]
        for name, failed_path, exit_code, error_code in cases:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                def get(capture, url, as_json=True):
                    if url == OFFICIAL:
                        return official_fixture()
                    if failed_path and failed_path in url:
                        raise DouyuApplicationError(error_code, 'kw cannot be empty' if error_code == 1 else 'Search blocked')
                    if '/searchVideo?' in url:
                        return {'data': {'relateVideo': [{'hashId': 'abc123', 'roomId': 12, 'upId': 'author',
                            'owner': 'Commentator', 'title': title}]}}
                    if '/betard/' in url:
                        return {'room': {'room_name': '2026-12-8 M联赛 A桌', 'nickname': 'Commentator',
                                         'up_id': 'author', 'show_status': 0, 'videoLoop': 0}}
                    if '/show/' in url:
                        return watch_fixture(url.rsplit('/', 1)[-1], title)
                    if '/authorShowVideoList?' in url:
                        return {'data': {'list': []}}
                    return {'data': {'list': [], 'relateVideo': []}}
                def init(capture, directory, offline=False):
                    capture.directory, capture.offline = directory, offline
                    capture.requests = [{'requested_at': '2026-12-08T02:00:00Z'}]
                args = argparse.Namespace(date=date(2026, 12, 8), output=directory, offline=False)
                with patch.object(Capture, '__init__', init), patch.object(Capture, 'get', get), redirect_stdout(StringIO()):
                    self.assertEqual(run(args), exit_code)
                report = json.loads((Path(directory) / 'report.json').read_text(encoding='utf-8'))
                sample = json.loads((Path(directory) / 'viewing.json').read_text(encoding='utf-8'))
                self.assertEqual(sample['collection'], report['collection'])
                self.assertEqual(sample['validation'], report['validation'])
                self.assertEqual(report['validation']['current_live_tables'], [])
                self.assertEqual(report['collection']['status'], 'failed' if exit_code else 'success')
                if failed_path:
                    self.assertEqual(len(report['issues']), 1)
                    self.assertEqual(report['issues'][0]['severity'], 'error' if exit_code else 'warning')
                if name == 'watch page':
                    self.assertEqual(sample['resources'], [])

    def test_invalid_official_data_still_stops_collection(self):
        for mode, stale in [('fallback', False), ('api', True)]:
            with self.subTest(mode=mode, stale=stale), tempfile.TemporaryDirectory() as directory:
                source = official_fixture()
                source.update(mode=mode, stale=stale)
                args = argparse.Namespace(date=date(2026, 12, 8), output=directory, offline=False)
                with patch.object(Capture, 'get', return_value=source), redirect_stdout(StringIO()):
                    with self.assertRaisesRegex(ValueError, 'Official JSON is stale or in fallback mode'):
                        run(args)
                self.assertFalse((Path(directory) / 'viewing.json').exists())

    def test_real_pipeline_keeps_partial_coverage_and_unsafe_titles_out_of_output(self):
        title = '【2026-12-7 23点场】B桌 Team10 Team11 Team12 Team13 SECRET_SCORE'
        def get(capture, url, as_json=True):
            if url == OFFICIAL:
                return official_fixture()
            if '/searchVideo?' in url:
                return {'data': {'relateVideo': [{'hashId': 'abc123', 'roomId': 12, 'upId': 'author',
                    'owner': 'Commentator', 'title': title, 'uploadDate': '2026-12-08'}]}}
            if '/search' in url:
                return {'data': {'list': [], 'relateVideo': []}}
            if '/authorShowVideoList?' in url:
                return {'data': {'list': []}}
            if '/betard/' in url:
                return {'room': {'room_name': '2026-12-8 M联赛 A桌', 'nickname': 'Commentator',
                                 'up_id': 'author', 'show_status': 1, 'videoLoop': 0}}
            if '/show/' in url:
                return watch_fixture(url.rsplit('/', 1)[-1], title)
            raise AssertionError(url)
        with tempfile.TemporaryDirectory() as directory:
            args = argparse.Namespace(date=date(2026, 12, 8), output=directory, offline=False)
            def init(capture, directory, offline=False):
                capture.directory, capture.offline = directory, offline
                capture.requests = [{'requested_at': '2026-12-08T02:00:00Z'}]
            with patch.object(Capture, '__init__', init), patch.object(Capture, 'get', get), redirect_stdout(StringIO()):
                status = run(args)
            self.assertEqual(status, 0)
            sample = json.loads((Path(directory) / 'viewing.json').read_text(encoding='utf-8'))
            report = json.loads((Path(directory) / 'report.json').read_text(encoding='utf-8'))
            self.assertEqual(report['validation']['status'], 'partial')
            self.assertEqual(report['validation']['past_replay_tables'], ['B'])
            self.assertTrue(any(r['kind'] == 'live' for r in sample['resources']))
            self.assertEqual(report['validation']['single_match_replay_resources'], 0)
            replay = next(r for r in sample['resources'] if r['kind'] == 'replay')
            self.assertEqual(replay['evidence']['dates'], ['2026-12-07'])
            self.assertEqual(replay['granularity'], 'recording_part')
            self.assertEqual(replay['match_ids'], ['7-1-1', '7-1-2'])
            for text in [json.dumps(sample), json.dumps(report)]:
                self.assertNotIn('SECRET_SCORE', text)
                self.assertNotIn('"title"', text)
                self.assertNotIn('"rank"', text)
                self.assertNotIn('"point"', text)

            def stale_live(capture, url, as_json=True):
                if '/betard/' in url:
                    return {'room': {'room_name': '2026-12-7 M联赛 A桌', 'nickname': 'Commentator', 'up_id': 'author',
                                     'show_status': 1, 'videoLoop': 0}}
                return get(capture, url, as_json)
            with patch.object(Capture, '__init__', init), patch.object(Capture, 'get', stale_live), redirect_stdout(StringIO()):
                self.assertEqual(run(args), 0)
            sample = json.loads((Path(directory) / 'viewing.json').read_text(encoding='utf-8'))
            report = json.loads((Path(directory) / 'report.json').read_text(encoding='utf-8'))
            self.assertFalse(any(r['kind'] == 'live' for r in sample['resources']))
            self.assertEqual(next(r['status'] for r in report['resources'] if r['kind'] == 'live'), 'stale_live_identity')

            def highlight(capture, url, as_json=True):
                result = get(capture, url, as_json)
                if '/searchVideo?' in url:
                    result['data']['relateVideo'][0]['isShort'] = 1
                return result
            with patch.object(Capture, '__init__', init), patch.object(Capture, 'get', highlight), redirect_stdout(StringIO()):
                self.assertEqual(run(args), 0)
            sample = json.loads((Path(directory) / 'viewing.json').read_text(encoding='utf-8'))
            self.assertFalse(any(r['kind'] == 'replay' for r in sample['resources']))

            def other_author(capture, url, as_json=True):
                result = get(capture, url, as_json)
                if '/searchVideo?' in url:
                    result['data']['relateVideo'][0]['owner'] = '立直解说卡卡'
                return result
            with patch.object(Capture, '__init__', init), patch.object(Capture, 'get', other_author), redirect_stdout(StringIO()):
                self.assertEqual(run(args), 0)
            sample = json.loads((Path(directory) / 'viewing.json').read_text(encoding='utf-8'))
            self.assertFalse(any(r['kind'] == 'replay' for r in sample['resources']))

            def direct_replays(capture, url, as_json=True):
                if '/searchVideo?' in url:
                    return {'data': {'list': [], 'relateVideo': []}}
                if '/authorShowVideoList?' in url:
                    return {'data': {'list': [{'video_list': [
                        {'hash_id': 'abc123', 'author': 'Commentator', 'title': title},
                        {'hash_id': 'other', 'author': 'Other author', 'title': title}]}]}}
                return get(capture, url, as_json)
            with patch.object(Capture, '__init__', init), patch.object(Capture, 'get', direct_replays), redirect_stdout(StringIO()):
                self.assertEqual(run(args), 0)
            sample = json.loads((Path(directory) / 'viewing.json').read_text(encoding='utf-8'))
            self.assertEqual([r['id'] for r in sample['resources'] if r['kind'] == 'replay'], ['abc123'])


if __name__ == '__main__':
    unittest.main()
