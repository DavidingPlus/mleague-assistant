"""Probe official match JSON -> automatically discovered Douyu watch pages (no media requests)."""

import argparse
from collections import Counter
from datetime import date, datetime, timedelta, timezone
import hashlib
from html import unescape
import json
from pathlib import Path
import re
import secrets
import ssl
import sys
import time
import unicodedata
from functools import lru_cache
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

JST = timezone(timedelta(hours=9))
OFFICIAL = 'https://m-league.jp/api/mleague/data?kind=games'
SEARCH = 'https://www.douyu.com/japi/search/api/'
USER_AGENT = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
              '(KHTML, like Gecko) Chrome/114.0.0.0 Safari/537.36 Edg/114.0.1823.51')
SEARCH_DELAY_SECONDS = 3
COMMENTATORS = json.loads((Path(__file__).resolve().parents[1] / 'src/commentators.json').read_text(encoding='utf-8'))
# Short names observed in Chinese commentary titles; unknown names are never guessed.
ALIASES = {
    'drivens': ['赤坂', '掘机', '掘进'], 'furinkazan': ['风林火山', '風林火山', '火山'],
    'fightclub': ['格斗', '格鬥', '格闘', 'konami'], 'abemas': ['涉谷', '涩谷', '渋谷', 'abemas'],
    'phoenix': ['凤凰', '鳳凰', 'phoenix'], 'raiden': ['雷电', '雷電', 'raiden'],
    'pirates': ['海盗', '海盜', 'pirates'], 'sakuraknights': ['樱花', '櫻花', 'サクラナイツ'],
    'beast': ['beast', '野兽', '野獸'], 'jets': ['地球', 'earthjets'],
}


def normalized(value):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', value or '')).casefold()


def dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def match_rows(official, reference_date, full_season=False):
    start, end = reference_date - timedelta(days=7), reference_date + timedelta(days=7)
    rows = []
    for game in official['games']:
        day = datetime.fromisoformat(game['date'].replace('Z', '+00:00')).astimezone(JST).date()
        if not full_season and not start <= day <= end:
            continue
        if game['desk'] not in (0, 1) or game['no'] not in (1, 2):
            raise ValueError('Unsupported table or round')
        # Future playoff dates can be announced before any teams qualify.
        # The publisher still rejects disappearance of a previously listed game.
        if day > reference_date and game.get('complete') is False and game['players'] == []:
            continue
        if len(game['players']) != 4:
            raise ValueError('Unsupported table, round or team count')
        players = sorted([{'team_id': p['teamId'], 'team': p['team'], 'slug': p['slug'],
                           'id': p.get('playerId'), 'name': p.get('name')} for p in game['players']],
                         key=lambda p: p['team_id'])
        if len({p['team_id'] for p in players}) != 4:
            raise ValueError('Duplicate teams')
        rows.append({'id': game['id'], 'date': day.isoformat(), 'table': 'AB'[game['desk']],
                     'round': game['no'], 'players': players})
    if not rows or len({m['id'] for m in rows}) != len(rows):
        raise ValueError('Missing matches or duplicate match IDs')
    return sorted(rows, key=lambda m: (m['date'], m['table'], m['round']))


def identity(text, season_year, teams):
    # Preserve boundaries between dates, recording hours and table labels.
    text = unicodedata.normalize('NFKC', text or '').casefold()
    compact = normalized(text)
    dates = set()
    for y, m, d in re.findall(r'(?<!\d)(20\d{2})[-./年](\d{1,2})[-./月](\d{1,2})(?:日)?(?!\d)', text):
        try:
            dates.add(date(int(y), int(m), int(d)).isoformat())
        except ValueError:
            pass
    if not dates:
        for m, d in re.findall(r'(?<!\d)(\d{1,2})[./月](\d{1,2})(?:日)?(?!\d)', text):
            try:
                dates.add(date(season_year + (int(m) < 7), int(m), int(d)).isoformat())
            except ValueError:
                pass
    tables = {t.upper() for t in re.findall(r'(?<![a-z0-9])([ab])[桌卓]', text)}
    if re.search(r'白[桌卓]', text):
        tables.add('A')
    if re.search(r'[黑黒][桌卓]', text):
        tables.add('B')
    rounds = {int({'一': '1', '二': '2'}.get(r, r))
              for r in re.findall(r'第([12一二])(?:場|场|戦|战|試合|试合)', text)}
    team_ids = {t['team_id'] for t in teams
                if any(normalized(alias) in compact for alias in [t['team'], *ALIASES.get(t['slug'], [])])}
    return {'dates': sorted(dates), 'tables': sorted(tables), 'rounds': sorted(rounds),
            'team_ids': sorted(team_ids),
            'event_named': bool(re.search(r'(?<![a-z0-9])m(?:[-_.]?league|[联聯]赛|リーグ)', text))}


def associate(evidence, matches):
    if len(evidence['dates']) != 1 or len(evidence['tables']) > 1 or len(evidence['rounds']) > 1:
        return 'insufficient_identity', []
    found = [m for m in matches if m['date'] == evidence['dates'][0]]
    if evidence['tables']:
        found = [m for m in found if m['table'] == evidence['tables'][0]]
    if len(evidence['team_ids']) == 4:
        found = [m for m in found if {p['team_id'] for p in m['players']} == set(evidence['team_ids'])]
    elif evidence['team_ids']:
        # Partial mentions cannot prove a four-team lineup; contradictions still reject a candidate.
        found = [m for m in found if set(evidence['team_ids']) <= {p['team_id'] for p in m['players']}]
    if not found:
        return 'identity_conflict', []
    # Event-only / dual-screen feeds have no proven table; label that scope explicitly.
    if evidence['event_named'] and not evidence['tables'] and not evidence['team_ids'] and not evidence['rounds']:
        return 'event_metadata', [m['id'] for m in found]
    strong = len(evidence['team_ids']) == 4 or (evidence['event_named'] and len(evidence['tables']) == 1)
    if not strong:
        return 'candidate_only', [m['id'] for m in found]
    if evidence['rounds']:
        found = [m for m in found if m['round'] == evidence['rounds'][0]]
        return ('match_metadata' if len(found) == 1 else 'ambiguous'), [m['id'] for m in found]
    if len(found) == 2 and len({m['table'] for m in found}) == 1:
        return 'table_metadata', [m['id'] for m in found]
    return 'ambiguous', [m['id'] for m in found]


class DouyuApplicationError(ValueError):
    def __init__(self, code, message):
        self.code = code
        super().__init__(f'Douyu application error {code}: {str(message)[:160]}')


def merge_replays(previous, current, observed, matches):
    if previous.get('schema') != 'douyu-link-probe-1' or previous.get('collection', {}).get('status') != 'success':
        raise ValueError('Previous snapshot must be a successful viewing snapshot')
    by_id = {m['id']: m for m in matches}
    authors = {c['name'] for c in COMMENTATORS}
    rejected = {r['id'] for r in observed if r['kind'] == 'replay' and
                r['page_status'] in ('identity_unconfirmed', 'request_failed')}
    retained = {}
    for resource in previous.get('resources', []):
        rid = resource.get('id', '')
        linked = [by_id.get(mid) for mid in resource.get('match_ids', [])]
        event_scope = resource.get('granularity') == 'event_session' and resource.get('status') == 'event_metadata'
        if (resource.get('kind') != 'replay' or resource.get('author') not in authors or rid in rejected
                or not re.fullmatch(r'[A-Za-z0-9]+', rid)
                or resource.get('url') != 'https://v.douyu.com/show/' + rid
                or resource.get('page_status') != 'metadata_consistent'
                or resource.get('status') not in ('event_metadata', 'table_metadata', 'match_metadata')
                or resource.get('granularity') not in ('match', 'recording_part', 'table_session', 'event_session')
                or ((resource.get('granularity') == 'event_session') != (resource.get('status') == 'event_metadata'))
                or (resource.get('granularity') == 'match' and (len(linked) != 1 or resource.get('status') != 'match_metadata'))
                or not linked or any(m is None for m in linked)):
            continue
        if len({m['date'] if event_scope else (m['date'], m['table']) for m in linked}) == 1:
            retained[('replay', rid)] = {key: resource[key] for key in (
                'id', 'kind', 'url', 'author', 'status', 'granularity', 'match_ids', 'page_status')}
    retained.update({(r['kind'], r['id']): r for r in current})
    return list(retained.values())


class CollectionTimeout(Exception):
    pass


@lru_cache(maxsize=1)
def tls_context():
    try:
        return ssl.create_default_context()
    except ssl.SSLError:
        if sys.platform != 'win32':
            raise
        # Some Windows certificate stores contain malformed entries; certifi retains certificate verification.
        try:
            import certifi
        except ImportError as error:
            raise RuntimeError('Windows CA store failed; install certifi with python -m pip install certifi') from error
        return ssl.create_default_context(cafile=certifi.where())


class Capture:
    def __init__(self, directory, offline=False, deadline=None):
        self.directory, self.offline = directory, offline
        self.deadline = deadline
        # One anonymous device per run; never rotate identities in response to a block.
        self.device_id = secrets.token_hex(16)
        self.requests = json.loads((directory / 'requests.json').read_text(encoding='utf-8')) if offline else []

    def get(self, url, as_json=True):
        parsed = urlsplit(url)
        allowed = ((parsed.hostname == 'm-league.jp' and parsed.path == '/api/mleague/data')
                   or (parsed.hostname == 'www.douyu.com' and
                       (parsed.path in ('/japi/search/api/searchShow', '/japi/search/api/searchUser',
                                        '/japi/search/api/searchVideo') or re.fullmatch(r'/betard/\d+', parsed.path)))
                   or (parsed.hostname == 'v.douyu.com' and
                       (parsed.path == '/wgapi/vod/center/authorShowVideoList'
                        or re.fullmatch(r'/show/[A-Za-z0-9]+', parsed.path))))
        if parsed.scheme != 'https' or not allowed:
            raise ValueError('Only known metadata and watch-page endpoints are allowed')
        path = self.directory / 'raw' / (hashlib.sha256(url.encode()).hexdigest() + '.txt')
        if self.offline:
            body = path.read_text(encoding='utf-8')
        else:
            delay = SEARCH_DELAY_SECONDS if url.startswith(SEARCH) else .3
            if self.deadline is not None and time.monotonic() + delay + 1 >= self.deadline:
                raise CollectionTimeout('Collection time budget exhausted')
            time.sleep(delay)
            row = {'url': url, 'requested_at': datetime.now(timezone.utc).isoformat(), 'http_status': None}
            try:
                headers = {'User-Agent': USER_AGENT, 'Referer': 'https://www.douyu.com/search/'}
                if parsed.hostname == 'www.douyu.com':
                    headers['Cookie'] = f'dy_did={self.device_id};acf_did={self.device_id}'
                timeout = min(20, max(1, self.deadline - time.monotonic())) if self.deadline else 20
                with urlopen(Request(url, headers=headers), timeout=timeout, context=tls_context()) as response:
                    row['http_status'] = response.status
                    body = response.read().decode('utf-8')
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(body, encoding='utf-8')
                row['sha256'] = hashlib.sha256(body.encode()).hexdigest()
            except Exception as error:
                row.update(http_status=getattr(error, 'code', None), error_type=type(error).__name__)
                raise
            finally:
                self.requests.append(row)
                dump(self.directory / 'requests.json', self.requests)
        result = json.loads(body) if as_json else body
        if as_json and 'error' in result and result['error'] != 0:
            error = DouyuApplicationError(result['error'], result.get('msg', ''))
            if not self.offline:
                row.update(api_error_code=error.code, error_type=type(error).__name__)
                dump(self.directory / 'requests.json', self.requests)
            raise error
        return result


def run(args):
    directory = Path(args.output)
    capture = Capture(directory, args.offline)
    capture.deadline = getattr(args, 'deadline', None)
    issues = []
    discovery = {'status': 'completed', 'skipped_searches': 0}

    def optional(url, supplementary=False):
        search_request = url.startswith(SEARCH)
        if search_request and discovery['status'] == 'blocked':
            discovery['skipped_searches'] += 1
            return {}
        try:
            return capture.get(url)
        except CollectionTimeout:
            raise
        except Exception as error:
            blocked = search_request and getattr(error, 'code', None) in (8, 9, 429)
            issue = {'url': url, 'error_type': type(error).__name__, 'message': str(error)[:160],
                     'severity': 'warning' if supplementary and not blocked else 'error'}
            if isinstance(error, DouyuApplicationError):
                issue['api_error_code'] = error.code
            if search_request:
                discovery['status'] = 'blocked' if blocked else 'incomplete'
            issues.append(issue)
            return {}

    official = capture.get(OFFICIAL)
    if official.get('mode') != 'api' or official.get('stale') is not False:
        raise ValueError('Official JSON is stale or in fallback mode')
    full_season = getattr(args, 'season', False)
    history_pages = getattr(args, 'history_pages', 1)
    max_page_checks = getattr(args, 'max_page_checks', 60)
    matches = match_rows(official, args.date, full_season)
    teams = list({p['team_id']: p for m in matches for p in m['players']}.values())
    season_year = official['season']['year']
    rooms, videos, room_data = {}, {}, {}
    authors = {normalized(c['name']): c for c in COMMENTATORS}
    for commentator in COMMENTATORS:
        rid = commentator['room_id']
        room = optional('https://www.douyu.com/betard/' + rid).get('room', {})
        if normalized(room.get('nickname') or room.get('owner_name')) != normalized(commentator['name']):
            continue
        rooms[rid], room_data[rid] = 1, room
    # Fixed verified rooms avoid search rankings, and reject other authors even if search ignores kw.
    for commentator in COMMENTATORS:
        url = SEARCH + 'searchVideo?' + urlencode({'kw': commentator['name'], 'page': 1, 'pageSize': 30})
        data = optional(url, supplementary=True).get('data', {})
        for row in data.get('relateVideo', []):
            author = authors.get(normalized(row.get('owner')))
            if row.get('hashId') and author and str(row.get('roomId')) == author['room_id']:
                videos[row['hashId']] = {'id': row['hashId'], 'room_id': row.get('roomId'),
                    'up_id': row.get('upId'), 'author': author['name'], 'title': row.get('title', ''),
                    'is_short': bool(row.get('isShort')), 'origin': 'video_search'}
    # Read each verified author's recordings directly, even if video search returned nothing.
    up_ids = {room['up_id'] for room in room_data.values() if room.get('up_id')}
    for up_id in sorted(up_ids):
        seen = set()
        for page in range(1, history_pages + 1):
            url = 'https://v.douyu.com/wgapi/vod/center/authorShowVideoList?' + urlencode({'up_id': up_id, 'page': page, 'limit': 30})
            rows = optional(url).get('data', {}).get('list', [])
            fresh = 0
            page_dates = []
            for row in rows:
                page_dates.extend(identity(row.get('time', ''), season_year, teams)['dates'])
                for video in row.get('video_list', []):
                    video_id = video.get('hash_id')
                    if video_id and video_id not in seen and normalized(video.get('author')) in authors:
                        seen.add(video_id)
                        fresh += 1
                        videos.setdefault(video_id, {'id': video_id, 'room_id': None, 'up_id': up_id,
                            'author': authors[normalized(video.get('author'))]['name'], 'title': video.get('title', ''),
                            'is_short': False, 'origin': 'author_replays'})
            # Stop on exhausted/repeated pages or once the descending archive predates the season.
            if not fresh or (page_dates and min(page_dates) < matches[0]['date']):
                break
    resources = []
    # Python 3.10 requires an explicit UTC offset instead of the ISO 8601 Z suffix.
    requested_at = datetime.fromisoformat(capture.requests[0]['requested_at'].replace('Z', '+00:00'))
    observed_day = requested_at.astimezone(JST).date().isoformat()
    for room_id in sorted(rooms):
        room = room_data.get(room_id, {})
        if not room:
            continue
        title = room.get('room_name', '')
        evidence = identity(title, season_year, teams)
        live = room.get('show_status') == 1 and room.get('videoLoop') != 1
        # A live observation belongs to today, never to a past date left in an unchanged room title.
        stale_title = live and evidence['dates'] and evidence['dates'] != [observed_day]
        if live and not evidence['dates']:
            evidence['dates'] = [observed_day]
            evidence['date_basis'] = 'live_observation'
        status, ids = associate(evidence, matches)
        if stale_title:
            status, ids = 'stale_live_identity', []
        resources.append({'id': room_id, 'kind': 'live', 'url': 'https://www.douyu.com/' + room_id,
            'room_id': room_id, 'author': authors[normalized(room.get('nickname') or room.get('owner_name'))]['name'],
            'is_live': live, 'status': status if live else 'offline_candidate',
            'granularity': 'match' if status == 'match_metadata' else 'event_session' if status == 'event_metadata' else 'table_session',
            'match_ids': ids, 'evidence': evidence, 'page_status': 'room_metadata_received'})
    excluded_clips = 0
    for video_id, video in sorted(videos.items()):
        if video['is_short'] or re.search(r'高光|集锦|集錦|精华|精華|切片|采访|インタビュー|幕后|ハイライト|ダイジェスト', video['title']):
            excluded_clips += 1
            continue
        evidence = identity(video['title'], season_year, teams)
        status, ids = associate(evidence, matches)
        if not ids:
            continue
        # Date + table ties a recording to an event, but does not prove it contains either full match.
        resources.append({'id': video_id, 'kind': 'replay', 'url': 'https://v.douyu.com/show/' + video_id,
            'room_id': str(video['room_id']) if video.get('room_id') else None, 'author': video['author'],
            'status': status, 'granularity': 'match' if status == 'match_metadata' else 'event_session' if status == 'event_metadata' else 'recording_part',
            'match_ids': ids, 'evidence': evidence, 'page_status': 'not_checked'})
    confirmed = [r for r in resources if r['status'] in ('table_metadata', 'match_metadata', 'event_metadata')]
    previous_path = getattr(args, 'previous', None)
    previous = json.loads(Path(previous_path).read_text(encoding='utf-8')) if previous_path else None
    known = {r['id'] for r in previous.get('resources', []) if r.get('kind') == 'replay'} if previous else set()
    replay_checks = sorted((r for r in confirmed if r['kind'] == 'replay'), key=lambda r: (
        r['id'] in known, -date.fromisoformat(r['evidence']['dates'][0]).toordinal(), r['id']))
    for resource in replay_checks[:max_page_checks]:
        try:
            html = capture.get(resource['url'], as_json=False)
            title_match = re.search(r'<title[^>]*>(.*?)</title>', html, re.S | re.I)
            page_evidence = identity(unescape(title_match[1]) if title_match else '', season_year, teams)
            page_status, page_ids = associate(page_evidence, matches)
            resource['page_status'] = 'metadata_consistent' if page_status == resource['status'] and set(page_ids) == set(resource['match_ids']) else 'identity_unconfirmed'
        except CollectionTimeout:
            raise
        except Exception as error:
            resource['page_status'] = 'request_failed'
            issues.append({'url': resource['url'], 'error_type': type(error).__name__, 'severity': 'error'})
    usable = [r for r in confirmed if r['page_status'] in ('metadata_consistent', 'room_metadata_received')]
    if previous is not None:
        usable = merge_replays(previous, usable, resources, matches)
    usable.sort(key=lambda r: (r['kind'], r['id']))
    live_tables = {m['table'] for m in matches if m['date'] == args.date.isoformat()
                   and any(r['kind'] == 'live' and m['id'] in r['match_ids'] for r in usable)}
    replay_tables = {m['table'] for m in matches if m['date'] < args.date.isoformat()
                     and any(r['kind'] == 'replay' and m['id'] in r['match_ids'] for r in usable)}
    error_count = sum(i['severity'] == 'error' for i in issues)
    collection = {'status': 'failed' if error_count else 'success',
                  'error_count': error_count, 'warning_count': len(issues) - error_count}
    validation = {'status': 'blocked' if discovery['status'] == 'blocked' else
                           'passed' if live_tables == {'A', 'B'} and replay_tables == {'A', 'B'} and not error_count else 'partial',
        'current_live_tables': sorted(live_tables), 'past_replay_tables': sorted(replay_tables),
        'single_match_replay_resources': sum(r['kind'] == 'replay' and r['granularity'] == 'match' for r in usable),
        'playback_verified': False, 'authorization_verified': False}
    sample = {'schema': 'douyu-link-probe-1', 'reference_date': args.date.isoformat(),
              'season': {'year': season_year, 'name': official['season'].get('name', str(season_year))},
              'collection': collection, 'validation': validation,
              'matches': matches, 'resources': usable}
    metrics = {'official_total': len(official['games']), 'window_matches': len(matches),
        'discovered_videos': len(videos), 'discovered_rooms': len(rooms),
        'excluded_clips': excluded_clips,
        'resource_statuses': dict(Counter(r['status'] for r in resources)),
        'page_statuses': dict(Counter(r['page_status'] for r in resources)),
        'official_snapshot_age_seconds': round((requested_at
            - datetime.fromisoformat(official['fetchedAt'].replace('Z', '+00:00'))).total_seconds(), 3)}
    report = {'schema': 'douyu-link-probe-1', 'reference_date': args.date.isoformat(),
              'captured_at': capture.requests[0]['requested_at'], 'source_fetched_at': official['fetchedAt'],
              'metrics': metrics, 'collection': collection, 'discovery': discovery,
              'validation': validation, 'issues': issues, 'resources': resources,
              'limits': {'search_pages_per_keyword': 1, 'search_delay_seconds': SEARCH_DELAY_SECONDS,
                         'max_authors': 3, 'max_rooms': 3, 'max_author_pages': history_pages,
                         'full_season': full_season, 'max_page_checks': max_page_checks}}
    dump(directory / 'viewing.json', sample)
    dump(directory / 'report.json', report)
    summary = '# Official JSON → Douyu link probe\n\n```json\n' + json.dumps(
        {'metrics': metrics, 'collection': collection, 'discovery': discovery,
         'validation': validation, 'issues': issues}, ensure_ascii=False, indent=2) + '\n```\n'
    summary += ('\nCollection status controls CI success and viewing JSON upload. '
                'Coverage status separately records live/replay evidence; '
                'offline rooms and missing coverage do not fail an otherwise successful collection.\n')
    if discovery['status'] == 'blocked':
        summary += ('\nDouyu search was blocked; zero discoveries do not mean no resources exist. '
                    'Remaining searches were skipped without retries. '
                    'The runner access path remains unverified.\n')
    (directory / 'summary.md').write_text(summary, encoding='utf-8')
    print(summary)
    return 0 if collection['status'] == 'success' else 1


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--date', type=date.fromisoformat, default=datetime.now(JST).date())
    parser.add_argument('--output', default='scripts/output/douyu')
    parser.add_argument('--offline', action='store_true', help='Reuse the exact captured metadata without network')
    parser.add_argument('--season', action='store_true', help='Include every match returned for the current season')
    parser.add_argument('--history-pages', type=int, choices=range(1, 21), default=1, metavar='1..20')
    parser.add_argument('--max-page-checks', type=int, choices=range(1, 601), default=60, metavar='1..600')
    parser.add_argument('--previous', help='Retain verified season replays from an earlier successful snapshot')
    raise SystemExit(run(parser.parse_args()))
