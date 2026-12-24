"""Probe official match JSON -> automatically discovered Douyu watch pages (no media requests)."""

import argparse
from collections import Counter
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import sys
import time
from functools import lru_cache
from urllib.parse import urlsplit
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

if __package__:
    from .replays import SEARCH, ReplayCollector, associate, identity, normalized, order_resources
else:
    from replays import SEARCH, ReplayCollector, associate, identity, normalized, order_resources

JST = timezone(timedelta(hours=9))
OFFICIAL = 'https://m-league.jp/api/mleague/data?kind=games'
USER_AGENT = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
              '(KHTML, like Gecko) Chrome/114.0.0.0 Safari/537.36 Edg/114.0.1823.51')
SEARCH_DELAY_SECONDS = 3
COMMENTATORS = json.loads((Path(__file__).resolve().parents[1] / 'src/commentators.json').read_text(encoding='utf-8'))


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
                r['page_status'] in ('identity_unconfirmed', 'unavailable', 'not_replay')}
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
                'id', 'kind', 'url', 'author', 'status', 'granularity', 'match_ids', 'page_status',
                'show_id', 'session_start', 'start_time', 'duration', 'upload_date') if key in resource}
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
        self.timeout = 15
        self.budget = 180
        self.interval_ms = 300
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
                       (parsed.path in ('/wgapi/vod/center/authorShowVideoList', '/wgapi/vod/center/getShowReplayList')
                        or re.fullmatch(r'/show/[A-Za-z0-9]+', parsed.path))))
        if parsed.scheme != 'https' or parsed.netloc != parsed.hostname or not allowed:
            raise ValueError('Only known metadata and watch-page endpoints are allowed')
        path = self.directory / 'raw' / (hashlib.sha256(url.encode()).hexdigest() + '.txt')
        if self.offline:
            body = path.read_text(encoding='utf-8')
        else:
            delay = max(SEARCH_DELAY_SECONDS if url.startswith(SEARCH) else .3, self.interval_ms / 1000)
            if len(self.requests) >= self.budget or (
                    self.deadline is not None and time.monotonic() + delay + 1 >= self.deadline):
                raise CollectionTimeout('Collection time budget exhausted')
            time.sleep(delay)
            start = time.monotonic()
            row = {'url': url, 'requested_at': datetime.now(timezone.utc).isoformat(), 'http_status': None}
            try:
                headers = {'User-Agent': USER_AGENT, 'Referer': 'https://www.douyu.com/search/'}
                if parsed.hostname == 'www.douyu.com':
                    headers['Cookie'] = f'dy_did={self.device_id};acf_did={self.device_id}'
                timeout = min(self.timeout, max(1, self.deadline - time.monotonic())) if self.deadline else self.timeout
                with urlopen(Request(url, headers=headers), timeout=timeout, context=tls_context()) as response:
                    row['http_status'] = response.status
                    body = response.read(4_194_305)
                    if len(body) > 4_194_304:
                        raise ValueError('Oversized metadata response')
                    row['bytes'] = len(body)
                    body = body.decode('utf-8')
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(body, encoding='utf-8')
                row['sha256'] = hashlib.sha256(body.encode()).hexdigest()
            except Exception as error:
                row.update(http_status=getattr(error, 'code', None), error_type=type(error).__name__)
                raise
            finally:
                row['elapsed_ms'] = round(1000 * (time.monotonic() - start))
                self.requests.append(row)
                dump(self.directory / 'requests.json', self.requests)
        result = json.loads(body) if as_json else body
        if as_json and not isinstance(result, dict):
            raise ValueError('Invalid metadata response')
        if as_json and 'error' in result and result['error'] not in (0, '0'):
            code = result['error']
            if not isinstance(code, (int, str)) or not re.fullmatch(r'-?\d+', str(code)):
                raise ValueError('Invalid Douyu error code')
            error = DouyuApplicationError(int(code), result.get('msg', ''))
            if not self.offline:
                row.update(api_error_code=error.code, error_type=type(error).__name__)
                dump(self.directory / 'requests.json', self.requests)
            raise error
        return result


def read_reviews(path):
    entries = json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(entries, dict):
        raise ValueError('Reviews must be keyed by room/show')
    for key, entry in entries.items():
        if (not re.fullmatch(r'[1-9]\d*/[1-9]\d*', key) or not isinstance(entry, dict)
                or entry.get('decision') not in ('pending', 'confirm', 'reject')
                or entry.get('table') not in ('A', 'B')
                or not all(isinstance(entry.get(k), str) and entry[k].strip()
                           for k in ('date', 'up_id', 'evidence', 'reviewer'))
                or not isinstance(entry.get('ids'), list) or not entry['ids']
                or not all(isinstance(i, str) and re.fullmatch(r'[A-Za-z0-9]+', i) for i in entry['ids'])):
            raise ValueError('Invalid review scope or missing evidence')
    return entries


def run(args):
    directory = Path(args.output)
    args.review_entries = read_reviews(args.reviews) if getattr(args, 'reviews', None) else {}
    capture = Capture(directory, args.offline)
    started = time.monotonic()
    cpu_start = time.process_time()
    capture.deadline = getattr(args, 'deadline', None)
    if capture.deadline is None:
        capture.deadline = started + getattr(args, 'time_budget', 780)
    capture.timeout = getattr(args, 'timeout', 15)
    capture.budget = getattr(args, 'request_budget', 180)
    capture.interval_ms = getattr(args, 'request_interval_ms', 300)
    issues = []
    discovery = {'status': 'completed', 'skipped_searches': 0}

    def fetch(url, *, field=None, optional=False, watch=False):
        search = url.startswith(SEARCH)
        if discovery['status'] in ('blocked', 'budget'):
            if search:
                discovery['skipped_searches'] += 1
            return None
        retries = getattr(args, 'retries', 0)
        for attempt in range(retries + 1):
            try:
                data = capture.get(url, as_json=not watch)
                if field:
                    if not isinstance(data.get('data'), dict):
                        raise ValueError('Missing response data')
                    rows = data['data'].get(field)
                    if not isinstance(rows, list) or not all(isinstance(v, dict) for v in rows):
                        raise ValueError('Invalid metadata list')
                    if 'authorShowVideoList?' in url and any(
                            not isinstance(row.get('video_list', []), list) or
                            not all(isinstance(v, dict) for v in row.get('video_list', [])) for row in rows):
                        raise ValueError('Invalid archive video list')
                    return rows
                return data
            except (OSError, URLError, ValueError, CollectionTimeout) as error:
                code = getattr(error, 'code', None)
                blocked = code in (8, 9, 401, 403, 429)
                exhausted = isinstance(error, CollectionTimeout)
                if (not blocked and attempt < retries and
                        (isinstance(error, (TimeoutError, ConnectionError)) or code in (502, 503, 504))):
                    time.sleep(2 ** attempt)
                    continue
                if blocked:
                    discovery['status'] = 'blocked'
                elif discovery['status'] != 'blocked':
                    discovery['status'] = 'budget' if exhausted else 'incomplete'
                issue = {'url': url, 'error_type': type(error).__name__,
                         'severity': 'warning' if optional and not blocked else 'error'}
                if isinstance(error, DouyuApplicationError):
                    issue['api_error_code'] = code
                elif isinstance(error, HTTPError):
                    issue['http_status'] = code
                issues.append(issue)
                if watch and not exhausted:
                    return code if isinstance(error, HTTPError) and code in (404, 410) else False
                return None

    official = capture.get(OFFICIAL)
    if official.get('mode') != 'api' or official.get('stale') is not False:
        raise ValueError('Official JSON is stale or in fallback mode')
    full_season = getattr(args, 'season', False)
    max_page_checks = getattr(args, 'max_page_checks', 60)
    matches = match_rows(official, args.date, full_season)
    teams = list({p['team_id']: p for m in matches for p in m['players']}.values())
    season_year = official['season']['year']
    rooms, room_data = {}, {}
    authors = {normalized(c['name']): c for c in COMMENTATORS}
    for commentator in COMMENTATORS:
        rid = commentator['room_id']
        response = fetch('https://www.douyu.com/betard/' + rid)
        room = (response or {}).get('room')
        if not isinstance(room, dict) or str(room.get('room_id', rid)) != rid:
            if response is not None:
                issues.append({'error_type': 'InvalidRoom', 'severity': 'error'})
            continue
        if normalized(room.get('nickname') or room.get('owner_name')) != normalized(commentator['name']):
            continue
        rooms[rid], room_data[rid] = 1, room
    resources = []
    # Python 3.10 requires an explicit UTC offset instead of the ISO 8601 Z suffix.
    requested_at = datetime.fromisoformat(capture.requests[0]['requested_at'].replace('Z', '+00:00'))
    observed_day = requested_at.astimezone(JST).date().isoformat()
    for room_id in sorted(rooms):
        room = room_data.get(room_id, {})
        if not room:
            continue
        title = room.get('room_name', '')
        evidence = identity(title, season_year, teams, live=True)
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
    previous_path = getattr(args, 'previous', None)
    previous = json.loads(Path(previous_path).read_text(encoding='utf-8')) if previous_path else None
    retained = merge_replays(previous, [], [], matches) if previous else []
    state_path = getattr(args, 'state', None)
    state = {}
    if state_path and Path(state_path).exists():
        try:
            state = json.loads(Path(state_path).read_text(encoding='utf-8'))
            if (not isinstance(state, dict) or
                    any(not isinstance(state.get(k, {}), dict) for k in ('sessions', 'videos', 'up', 'search_at')) or
                    (state.get('snapshot_at') and state['snapshot_at'] != (previous or {}).get('captured_at'))):
                raise ValueError('State does not belong to the published snapshot')
        except (ValueError, OSError):
            state = {}
            issues.append({'error_type': 'StateUnreadable', 'severity': 'warning'})
    replay = ReplayCollector(args, fetch, COMMENTATORS, room_data, matches, season_year, retained,
                             state, int(requested_at.timestamp()),
                             stopped=lambda: discovery['status'] in ('blocked', 'budget'))
    existing_sessions = set(replay.sessions)
    existing_videos = set(replay.videos)
    published, observed, sessions = replay.collect()
    # Private audit scope. Completion flags and all results stay out of viewing.json.
    match_ids = {m['id'] for m in matches}
    replay.state['completed_match_ids'] = [g['id'] for g in official['games']
                                           if g.get('complete') is True and g['id'] in match_ids]
    if replay.empty_archives:
        issues.append({'error_type': 'EmptyArchive', 'severity': 'warning', 'count': len(replay.empty_archives)})
    resources.extend(observed)
    usable = [r for r in resources if r['kind'] == 'live' and
              r['status'] in ('table_metadata', 'match_metadata', 'event_metadata')] + published
    if previous is not None:
        usable = merge_replays(previous, usable, observed, matches)
    order_resources(usable, matches)
    if len(rooms) != len(COMMENTATORS) and not any(i['severity'] == 'error' for i in issues):
        issues.append({'error_type': 'UnverifiedRooms', 'severity': 'warning' if rooms else 'error'})
    if len(replay.up) < len(rooms):
        issues.append({'error_type': 'MissingAuthors', 'severity': 'warning' if replay.up else 'error'})
    if replay.successful_sources and discovery['status'] != 'blocked':
        for issue in issues:
            if '/betard/' in issue.get('url', '') or 'authorShowVideoList?' in issue.get('url', ''):
                issue['severity'] = 'warning'
    changed = sum(p.get('last_check') == 'structure_changed' for p in replay.videos.values())
    if changed:
        issues.append({'error_type': 'WatchSchemaChanged', 'severity': 'warning', 'count': changed})
    dump(directory / 'replay-state.json', replay.state)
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
    public_ids = {r['id'] for r in usable if r['kind'] == 'replay'}
    old_ids = {r['id'] for r in retained}
    for session in sessions:
        session['retained'] = len(public_ids.intersection(session['ids'])) - session['linked']
    rejected = sum(r['page_status'] in ('identity_unconfirmed', 'not_replay', 'unavailable') or
                   r['status'] in ('excluded_program', 'outside_schedule') for r in observed if r['id'] not in public_ids)
    metrics = {'official_total': len(official['games']), 'window_matches': len(matches),
        'discovered_videos': len(replay.videos), 'discovered_rooms': len(rooms),
        'excluded_clips': replay.excluded, 'pages': replay.page_counts,
        'offline': args.offline, 'request_count': 0 if args.offline else len(capture.requests),
        'watch_checks': replay.checks, 'show_lookups': replay.lookups,
        'new_sessions': len(replay.sessions.keys() - existing_sessions),
        'new_videos': len(replay.videos.keys() - existing_videos),
        'added': len(public_ids - old_ids), 'removed': len(old_ids - public_ids),
        'cpu_ms': round((time.process_time() - cpu_start) * 1000),
        'elapsed_ms': round((time.monotonic() - started) * 1000),
        'request_ms': 0 if args.offline else sum(r.get('elapsed_ms', 0) for r in capture.requests),
        'bytes': 0 if args.offline else sum(r.get('bytes', 0) for r in capture.requests),
        'published_replays': len(public_ids), 'rejected': rejected,
        'unlinked': len(replay.videos.keys() - public_ids) - rejected,
        'legacy_remaining': sum(r['kind'] == 'replay' and not r.get('start_time') for r in usable),
        'archive_shows': len(replay.archive_seen),
        'sessions': len(sessions), 'completeness': dict(Counter(s['completeness'] for s in sessions)),
        'confidence': dict(Counter(s['confidence'] for s in sessions)),
        'resource_statuses': dict(Counter(r['status'] for r in resources)),
        'page_statuses': dict(Counter(r['page_status'] for r in resources)),
        'official_snapshot_age_seconds': round((requested_at
            - datetime.fromisoformat(official['fetchedAt'].replace('Z', '+00:00'))).total_seconds(), 3)}
    if sys.platform.startswith('linux'):
        import resource
        metrics['peak_rss_kib'] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    report = {'schema': 'douyu-link-probe-1', 'reference_date': args.date.isoformat(),
              'captured_at': capture.requests[0]['requested_at'], 'source_fetched_at': official['fetchedAt'],
              'metrics': metrics, 'collection': collection, 'discovery': discovery,
              'validation': validation, 'issues': issues, 'resources': resources, 'sessions': sessions,
              'limits': {'search_pages_per_keyword': replay.search_pages, 'search_delay_seconds': SEARCH_DELAY_SECONDS,
                         'max_authors': len(COMMENTATORS), 'max_rooms': len(COMMENTATORS), 'max_author_pages': replay.history_pages,
                         'request_budget': capture.budget, 'request_interval_ms': capture.interval_ms,
                         'max_show_checks': replay.max_shows,
                         'full_season': full_season, 'max_page_checks': max_page_checks}}
    dump(directory / 'viewing.json', sample)
    dump(directory / 'report.json', report)
    summary = '# Official JSON → Douyu link probe\n\n```json\n' + json.dumps(
        {'metrics': metrics, 'collection': collection, 'discovery': discovery,
         'validation': validation, 'issues': issues}, ensure_ascii=False, indent=2) + '\n```\n'
    summary += ('\nOnly successful collections are eligible for publication. '
                'Coverage status separately records live/replay evidence; '
                'offline rooms and missing coverage do not fail an otherwise successful collection.\n')
    if discovery['status'] == 'blocked':
        summary += ('\nDouyu access was blocked; zero discoveries do not mean no resources exist. '
                    'Remaining requests were skipped without retries.\n')
    (directory / 'summary.md').write_text(summary, encoding='utf-8')
    print(summary)
    return 0 if collection['status'] == 'success' else 1


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--date', type=date.fromisoformat, default=datetime.now(JST).date())
    parser.add_argument('--output', default='scripts/output/douyu')
    parser.add_argument('--offline', action='store_true', help='Reuse the exact captured metadata without network')
    parser.add_argument('--season', action='store_true', help='Include every match returned for the current season')
    parser.add_argument('--state', help='Private replay-state.json from the preceding successful run')
    parser.add_argument('--reviews', help='Private decisions for verified shows that lack event evidence')
    limits = (
        ('history-pages', None, 1, 20), ('search-pages', 2, 0, 10), ('max-page-checks', 60, 1, 600),
        ('request-interval-ms', 300, 300, 30000),
        ('max-show-checks', 40, 0, 300), ('request-budget', 180, 5, 1000), ('time-budget', 780, 10, 810),
        ('timeout', 15, 1, 60), ('retries', 0, 0, 2))
    for key, default, minimum, maximum in limits:
        parser.add_argument('--' + key, type=int, choices=range(minimum, maximum + 1),
                            default=os.getenv('REPLAY_' + key.upper().replace('-', '_'), default),
                            metavar=f'{minimum}..{maximum}')
    parser.add_argument('--previous', help='Retain verified season replays from an earlier successful snapshot')
    args = parser.parse_args()
    # argparse checks choices on command-line arguments but not on environment defaults.
    for key, _, minimum, maximum in limits:
        value = getattr(args, key.replace('-', '_'))
        if value is not None and not minimum <= value <= maximum:
            parser.error(f'{key} must be in {minimum}..{maximum}')
    raise SystemExit(run(args))
