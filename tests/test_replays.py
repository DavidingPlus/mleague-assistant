"""Synthetic, offline cases for damaged feeds, timing and incremental collection."""
from datetime import date, datetime, timezone
import json
from types import SimpleNamespace
import unittest

from scripts.replays import (CST, ReplayCollector, completeness, identity, order_resources,
                             resolve_session, watch_content)

TEAMS = [{'team_id': slug, 'slug': slug, 'team': 'EARTH JETS' if slug == 'jets' else slug} for slug in
         ('drivens', 'sakuraknights', 'raiden', 'abemas', 'beast', 'jets', 'fightclub', 'pirates')]
MATCHES = [{'date': '2026-12-15', 'table': table, 'round': n, 'id': table + str(n),
            'players': [dict(p, name='Player' + str(i), id='P' + str(i)) for i, p in enumerate(TEAMS)
                        if (i < 4) == (table == 'B')]} for table in 'AB' for n in (1, 2)]
START = int(datetime(2026, 12, 15, 17, 50, tzinfo=CST).timestamp())
NOW = int(datetime(2026, 12, 16, tzinfo=timezone.utc).timestamp())


def evidence(title):
    return identity(title, 2026, TEAMS)


def page(vid, **fields):
    data = dict(hash_id=vid, room_id=1, up_id='up', author='host', show_id=42, title='ML黑桌',
                video_duration=12.5, start_time=START, is_replay='123')
    data.update(fields)
    return '<script>window.$DATA={ROOM:{},DATA:{content: ' + json.dumps(data) + '}}</script>'


class SessionTests(unittest.TestCase):
    def test_archive_team_abbreviation_and_attached_table_name(self):
        self.assertEqual(evidence('今天海盗JETS')['team_ids'], ['jets', 'pirates'])
        for unrelated in ['SuperJets', 'jets2', 'JETSKI', 'HTMLB桌', 'XM.LeagueA桌']:
            self.assertFalse(evidence(unrelated)['event_named'])
            self.assertFalse(evidence(unrelated)['team_ids'])
            self.assertFalse(evidence(unrelated)['tables'])
        for title in ['M.LeagueA桌官方解说', 'Ｍ-ＬＥＡＧＵＥ A桌']:
            self.assertTrue(evidence(title)['event_named'])
            self.assertEqual(evidence(title)['tables'], ['A'])

    def test_names_and_boundaries(self):
        for event in ['ML黑桌', 'M.League', 'm-league', 'Ｍ 聯賽', 'Mリーグ', 'Ｍ&#76;白卓']:
            self.assertTrue(evidence(event)['event_named'], event)
        for text in ['HTML', 'XML联赛', 'FM联赛', 'MLB', 'ML123', 'abc', 'TABLE', 'AB桌', 'cab', 'AB12']:
            self.assertFalse(evidence(text)['event_named'], text)
            self.assertEqual(evidence(text)['team_ids'], [], text)
        for label in ['AB', 'ABEMAS', 'ＡＢ', '澀谷AB', '海盗ＡＢ！']:
            self.assertIn('abemas', evidence(label)['team_ids'])
        for day in ['2026-12-15', '20261215', '12.15', '１２月１５日', '12-15', '2026 / 12 / 15']:
            self.assertEqual(evidence(day)['dates'], ['2026-12-15'])
        self.assertEqual(evidence('１月２日')['dates'], ['2027-01-02'])

    def test_matching_scopes_and_conflicts(self):
        def resolve(text):
            return resolve_session({'day': '2026-12-15', 'evidence': evidence(text)}, [], MATCHES)[:3]
        self.assertEqual(resolve('ML 白 桌'), ('confirmed', 'table_metadata', ['A1', 'A2']))
        self.assertEqual(resolve('黑桌赤坂樱花雷电AB'), ('confirmed', 'table_metadata', ['B1', 'B2']))
        self.assertEqual(resolve('ML黒卓第二场'), ('confirmed', 'match_metadata', ['B2']))
        for title in ['M联赛 双屏', 'M 联赛 A/B桌', 'ML双屏 白桌 黑桌']:
            self.assertEqual(resolve(title), ('confirmed', 'event_metadata', ['A1', 'A2', 'B1', 'B2']))
        for title in ['ML 白桌 B桌', 'ML 黑桌海盗', 'ML 白桌 12月14日']:
            self.assertEqual(resolve(title)[0], 'conflict')
        for title in ['最高位战女流名人战决赛', '复盘昨天ML白桌', 'ML黑桌複盤', 'M联赛集锦']:
            self.assertEqual(resolve(title)[0], 'non_target')
        self.assertEqual(resolve('今天看黑桌')[0], 'pending')

    def test_page_json_is_scoped_to_content(self):
        self.assertEqual(watch_content(page('abc') + '{"hash_id":"other"}')['hash_id'], 'abc')
        for html in ['<title>ML黑桌</title>', 'window.$DATA={DATA:{content: bad}}', '{"hash_id":"abc"}']:
            self.assertIsNone(watch_content(html))

    def test_distinct_completeness_states(self):
        self.assertEqual([completeness(*row) for row in [(0, 0, 0), (None, 1, 1), (1, 2, 2),
                                                         (3, 1, 1), (3, 3, 2), (3, 3, 3)]],
                         ['generating', 'unknown', 'unknown', 'partial', 'unverified', 'complete'])

    def test_stable_order_inside_shows(self):
        def make(vid, sid, time=None):
            return dict(id=vid, show_id=sid, author='host', kind='replay', match_ids=['A1'], start_time=time)
        rows = [make('a', '7', 8), make('y', '7', 1), make('b', '3', 2), make('z', '7'), make('x', '7', 1)]
        order_resources(rows, MATCHES)
        self.assertEqual([r['id'] for r in rows], list('xyazb'))

    def setUp(self):
        self.row = dict(time='2026-12-15 17点场', time_format='17:50', title='今天看黑桌', re_num=2, show_id=42,
                        replay_duration='07:00:12', video_list=[dict(hash_id='v1', author='host', start_time=START)])
        self.show = [dict(hash_id=vid, nickname='host', show_id=42, title='今天看黑桌') for vid in ['v1', 'v2']]
        self.search = [dict(hashId='v2', owner='host', roomId=1, upId='up', uploadDate='2026-12-17',
                            title='【2026-12-16 0点场】今天看黑桌')]
        self.pages = {'v1': page('v1'), 'v2': page('v2', title='【2026-12-16 0点场】今天看黑桌', start_time=START+7*3600)}
        self.calls = []

    def collect(self, state=None, now=NOW, old=(), **options):
        def fetch(url, **kwargs):
            self.calls.append(url)
            if 'authorShowVideoList' in url:
                return [self.row] if self.row else []
            if 'getShowReplayList' in url:
                return self.show
            if 'searchVideo' in url:
                return self.search
            return self.pages[url.split('/')[-1]]
        collector = ReplayCollector(SimpleNamespace(date=date(2026, 12, 16), season=True, **options), fetch,
                                    [{'name': 'host', 'room_id': '1'}], {'1': {'up_id': 'up'}},
                                    MATCHES, 2026, old, state or {}, now)
        result = collector.collect()
        self.state = collector.state
        return result

    def test_archive_empty_after_success_keeps_verified_history_without_search(self):
        old, _, _ = self.collect(search_pages=0)
        self.row = None
        self.calls.clear()
        new, _, _ = self.collect(self.state, NOW+600, old, search_pages=0)
        self.assertEqual(old, new)
        self.assertEqual(len(self.calls), 1)
        self.assertIn('authorShowVideoList?', self.calls[0])

    def test_missing_event_review_is_scoped_to_verified_set_and_revocable(self):
        self.pages['v1'] = page('v1', title='今天看黑桌')
        review = dict(decision='confirm', date='2026-12-15', up_id='up', table='B', ids=['v1', 'v2'],
                      evidence='PRIVATE_NOTE', reviewer='test')
        for change in ({'date': '2026-12-16'}, {'up_id': 'another'}, {'table': 'A'},
                       {'ids': ['v1']}, {'decision': 'reject'}, {'decision': 'pending'}):
            current, _, _ = self.collect(review_entries={'1/42': {**review, **change}})
            self.assertFalse(current)
        published, _, sessions = self.collect(review_entries={'1/42': review})
        self.assertEqual(len(published), 2)
        self.assertEqual(sessions[0]['review'], 'confirm')
        self.assertNotIn('PRIVATE_NOTE', json.dumps([published, self.state]))
        revoked, observed, _ = self.collect(self.state, NOW+600, published)
        self.assertEqual(revoked, [])
        self.assertTrue(all(r['page_status'] == 'identity_unconfirmed' for r in observed))
        self.pages['v2'] = page('v2', title='今天看白桌')
        self.assertFalse(self.collect(review_entries={'1/42': review})[0])

    def test_queued_sibling_cannot_contradict_published_table(self):
        self.row.update(title='ML黑桌')
        self.show[1]['title'] = 'ML白桌'
        published, _, sessions = self.collect(search_pages=0, max_page_checks=1)
        self.assertFalse(published)
        self.assertEqual(sessions[0]['reason'], 'table_change')

    def test_seed_waits_for_show_budget_even_if_its_watch_page_is_verified(self):
        self.row.update(title='ML黑桌')
        self.show[1]['title'] = 'ML白桌'
        published, _, sessions = self.collect(search_pages=0, max_show_checks=0)
        self.assertEqual(sessions[0]['verified'], 1)
        self.assertEqual(sessions[0]['reason'], 'awaiting_show_lookup')
        self.assertFalse(published)
        published, _, sessions = self.collect(self.state, NOW+600, search_pages=0)
        self.assertFalse(published)
        self.assertEqual(sessions[0]['reason'], 'table_change')
        self.show[1]['title'] = 'ML黑桌'
        self.collect(search_pages=0, max_show_checks=0)
        published, _, _ = self.collect(self.state, NOW+600, search_pages=0)
        self.assertEqual(len(published), 2)

    def test_review_content_is_not_automatically_published(self):
        self.row.update(title='今晚复盘黑桌')
        published, _, sessions = self.collect(search_pages=0)
        self.assertFalse(published)
        self.assertEqual(sessions[0]['verified'], 2)
        self.assertEqual(sessions[0]['reason'], 'excluded_program')

    def test_shared_show_evidence_midnight_short_tail_and_deduplication(self):
        published, _, sessions = self.collect()
        self.assertEqual(len(published), 2)
        self.assertEqual(sessions[0]['completeness'], 'complete')
        self.assertEqual(published[1]['match_ids'], ['B1', 'B2'])
        self.assertEqual(published[1]['duration'], 12.5)
        self.assertEqual(published[1]['upload_date'], '2026-12-17')
        self.assertEqual(self.state['videos']['v2']['sources'], ['show', 'search', 'page'])
        self.assertNotIn('今天看', json.dumps(self.state, ensure_ascii=False))
        self.calls.clear()
        repeated, _, _ = self.collect(self.state, NOW+600, published)
        self.assertEqual(repeated, published)
        self.assertFalse(any('/show/' in url or 'searchVideo' in url or 'getShowReplay' in url for url in self.calls))

    def test_late_generation_and_search_recovery(self):
        self.row.update(re_num=0, video_list=[])
        self.search = []
        self.assertEqual(self.collect()[2][0]['completeness'], 'generating')
        self.row.update(re_num=2, video_list=[dict(hash_id='v1', author='host')])
        self.show = None
        one, _, sessions = self.collect(self.state, NOW+600)
        self.assertEqual((len(one), sessions[0]['completeness']), (1, 'partial'))
        self.search = [dict(hashId='v2', owner='host', roomId=1, upId='up', title='ML黑桌')]
        two, _, sessions = self.collect(self.state, NOW+3600, one)
        self.assertEqual((len(two), sessions[0]['completeness']), (2, 'complete'))
        self.assertLessEqual(sum('searchVideo' in url for url in self.calls), 4)

    def test_cross_source_conflicts_and_malformed_watch_pages(self):
        for changes in [dict(room_id=2), dict(up_id='bad'), dict(show_id=43), dict(author='other'),
                        dict(hash_id='other'), dict(start_time=START-86400)]:
            self.pages['v2'] = page('v2', **changes)
            published, _, sessions = self.collect()
            self.assertEqual([r['id'] for r in published], ['v1'])
            self.assertEqual(sessions[0]['completeness'], 'unverified')
        self.pages['v2'] = page('v2', title='ML白桌')
        self.assertEqual(self.collect()[2][0]['confidence'], 'conflict')
        self.pages['v2'] = page('v2', title='ML黑桌 Player4')
        self.assertEqual(self.collect()[2][0]['reason'], 'player_conflict')
        self.pages['v2'] = '<title>ML黑桌</title>'
        self.assertEqual(len(self.collect()[0]), 1)

    def test_outages_keep_verified_metadata_and_permanent_removal_is_distinct(self):
        published, _, _ = self.collect()
        self.pages.update(v1=False, v2=410)
        current, observed, _ = self.collect(self.state, NOW+15*86400, published)
        self.assertEqual([p['id'] for p in current], ['v1'])
        self.assertCountEqual([p['page_status'] for p in observed], ['request_failed', 'unavailable'])
