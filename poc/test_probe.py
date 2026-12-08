"""Offline checks for identity matching and spoiler-safe output shape."""

import json
from pathlib import Path
import unittest

from probe import MetadataIE, blocking_issues, candidates, local_date, parse_mynavi, parse_x, program_delta, replay_identity


def validate_sample(sample):
    assert set(sample) == {'schema', 'reference_date', 'window', 'captured_at', 'source_fetched_at', 'teams', 'matches'}
    assert set(sample['window']) == {'from', 'to'}
    for t in sample['teams']:
        assert set(t) == {'id', 'name', 'slug'}
    for m in sample['matches']:
        assert set(m) == {'id', 'date', 'season_id', 'phase', 'table', 'round', 'start_at', 'time_status',
                          'players', 'lineup_status', 'lineup_sources', 'replay', 'broadcast', 'replay_status', 'broadcast_status'}
        assert len(m['players']) == 4 and len({p['team_id'] for p in m['players']}) == 4
        assert m['players'] == sorted(m['players'], key=lambda p: p['team_id'])
        for p in m['players']:
            assert set(p) == {'team_id', 'id', 'name'}
        assert (m['lineup_status'] == 'announced') == all(p['name'] for p in m['players'])
        if m['round'] == 2:
            assert m['start_at'] is None
        if m['replay']:
            assert set(m['replay']) == {'id', 'url'}
            assert m['replay']['url'] == 'https://abema.tv/video/episode/' + m['replay']['id']
        if m['broadcast']:
            assert set(m['broadcast']) == {'id', 'channel_id', 'url', 'start_at'}
            b = m['broadcast']
            assert b['url'] == f'https://abema.tv/channels/{b["channel_id"]}/slots/{b["id"]}'
        if m['broadcast_status'] == 'source_conflict':
            assert m['broadcast'] is None


class ProbeTest(unittest.TestCase):
    def test_source_warning_does_not_hide_matching_or_other_source_failures(self):
        warning = {'kind': 'x_probe_failed', 'severity': 'warning', 'error_type': 'HTTPError'}
        failures = [{'kind': 'cross_check_failed'}, {'kind': 'abema_probe_failed'},
                    {'kind': 'replay_ambiguous'}, {'kind': 'unknown_issue', 'severity': 'error'}]
        self.assertEqual(blocking_issues([warning]), [])
        self.assertEqual(blocking_issues([warning, *failures]), failures)

    def test_incremental_ids_are_idempotent(self):
        self.assertEqual(program_delta(['p1', 'p2'], ['p2', 'p3']), {'added_ids': ['p3'], 'removed_ids': ['p1']})
        self.assertEqual(program_delta(['p1', 'p2'], ['p2', 'p1']), {'added_ids': [], 'removed_ids': []})

    def test_japanese_date(self):
        self.assertEqual(local_date('2026-11-29T15:00:00.000Z'), '2026-11-30')

    def test_replay_uses_metadata_instead_of_video_number(self):
        p = {'id': '444-1_s90_p9999', 'episodeGroupId': '444-1_eg0',
             'episode': {'title': '【1/5 第2試合】'}, 'credit': {'casts': ['A', 'B', 'C', 'D', '実況:X']}}
        teams = dict(zip('ABCD', '1234'))
        self.assertEqual(replay_identity(p, 2026, teams), ('2027-01-05', 2, set('1234')))
        p['episodeGroupId'] = '444-1_eg10'
        self.assertIsNone(replay_identity(p, 2026, teams))

    def test_matching_refuses_to_guess_table(self):
        match = {'date': '2026-12-07', 'round': 1, 'players': [{'team_id': v} for v in '1234']}
        self.assertEqual(len(candidates([match, match], match['date'], 1, set('1234'))), 2)
        self.assertFalse(candidates([match], match['date'], 2, set('1234')))

    def test_x_requires_complete_announcement(self):
        roster = [{'id': n, 'name': n, 'team_id': n} for n in 'ABCD']
        html = '<article><a href="/m_league_/status/1"></a><div lang="ja">2026-27 12/7(月) 第2️⃣試合の出場選手発表\n'
        html += '\n'.join(f'{seat}家： #{name} TEAM' for seat, name in zip('東南西北', 'ABCD')) + '</div></article>'
        self.assertEqual(len(parse_x(html, roster)), 1)
        self.assertFalse(parse_x(html.replace('北家', '未知'), roster))
        self.assertFalse(parse_x(html.replace('出場選手発表', '試合結果'), roster))

    def test_stream_endpoint_is_blocked(self):
        with self.assertRaises(ValueError):
            MetadataIE()._download_json('https://api.abema.io/v1/media/token', 'id')
        with self.assertRaises(ValueError):
            MetadataIE()._download_json('https://vod-abematv.akamaized.net/program/a/playlist.m3u8', 'id')

    def test_unknown_html_is_empty(self):
        self.assertEqual(parse_mynavi('<html>login</html>', {}), [])
        self.assertEqual(parse_x('<html>login</html>', []), [])

    def test_mynavi_drops_results_and_keeps_pending_names(self):
        players = ''.join(f'<div class="mleague-entry__names"><p class="mleague-entry__team">{n}</p>'
                          '<p class="mleague-entry__player"></p><b class="point">99.9</b></div>' for n in 'ABCD')
        html = '<section class="mleague-schedule"><h3 class="mleague-schedule__header__title">2026.12.08（火）</h3>'
        html += '<section class="mleague-game"><h5 class="mleague-game__header__title">第2試合</h5>' + players + '</section></section>'
        rows = parse_mynavi(html, dict(zip('ABCD', '1234')))
        self.assertEqual(len(rows), 1)
        self.assertTrue(all(p['name'] is None and set(p) == {'team_id', 'name'} for p in rows[0]['players']))

    def test_committed_samples_have_only_allowed_fields(self):
        files = list((Path(__file__).parent / 'samples').glob('viewing-*.json'))
        self.assertTrue(files, 'A reviewed viewing sample must be present')
        for file in files:
            validate_sample(json.loads(file.read_text(encoding='utf-8')))


if __name__ == '__main__':
    unittest.main()
