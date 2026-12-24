"""Douyu replay identity and session collection. Raw titles are transient only."""
from datetime import date, datetime, timedelta, timezone
from html import unescape
import json
import re
import unicodedata
from urllib.parse import urlencode

CST = timezone(timedelta(hours=8))
CENTER = 'https://v.douyu.com/wgapi/vod/center/'
WATCH = 'https://v.douyu.com/show/'
SEARCH = 'https://www.douyu.com/japi/search/api/'
PUBLISHED = ('event_metadata', 'table_metadata', 'match_metadata')
# Short names observed in Chinese commentary titles; unknown names are never guessed.
ALIASES = {
    'drivens': ['赤坂', '掘机', '掘进'], 'furinkazan': ['风林火山', '風林火山', '火山'],
    'fightclub': ['格斗', '格鬥', '格闘', 'konami'], 'abemas': ['涉谷', '涩谷', '渋谷', 'abemas'],
    'phoenix': ['凤凰', '鳳凰', 'phoenix'], 'raiden': ['雷电', '雷電', 'raiden'],
    'pirates': ['海盗', '海盜', 'pirates'], 'sakuraknights': ['樱花', '櫻花', 'サクラナイツ'],
    'beast': ['beast', '野兽', '野獸'], 'jets': ['地球', 'earthjets'],
}


def normalized(value):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', value)).casefold() if isinstance(value, str) else ''


def identity(text, season_year, teams, live=False):
    # Preserve boundaries between dates, recording hours and table labels.
    text = text if isinstance(text, str) else ''
    if not live:
        text = unescape(unescape(text)).translate(str.maketrans('賽聯戰盤複雙螢幕臺專場隊澀', '赛联战盘复双屏幕台专场队涩'))
    text = unicodedata.normalize('NFKC', text).casefold()
    if not live:
        text = re.sub(r'(?<=\d)\s*([-./年月])\s*(?=\d)', r'\1', text)
        text = re.sub(r'(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)', r'\1-\2-\3', text)
        text = re.sub(r'(?<=[ab白黑黒])\s+(?=[桌卓])', '', text)
        # Separate a table label attached to the league name, without accepting e.g. HTML or MLB.
        text = re.sub(r'(?<![a-z0-9])(m\s*[-_.·]?\s*league)(?=[ab][桌卓])', r'\1 ', text)
    compact = normalized(text)
    dates = set()
    for y, m, d in re.findall(r'(?<!\d)(20\d{2})[-./年](\d{1,2})[-./月](\d{1,2})(?:日)?(?!\d)', text):
        try:
            dates.add(date(int(y), int(m), int(d)).isoformat())
        except ValueError:
            pass
    if not dates or not live:
        short = re.sub(r'20\d{2}[-./年]\d{1,2}[-./月]\d{1,2}', '', text)
        separator = r'[./月]' if live else r'[-./月]'
        for m, d in re.findall(r'(?<!\d)(\d{1,2})' + separator + r'(\d{1,2})(?:日)?(?!\d)', short):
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
    event = re.search(r'(?<![a-z0-9])m(?:[-_.]?league|[联聯]赛|リーグ)', text)
    if not live:
        if re.search(r'(?<![a-z0-9])jets(?![a-z0-9])', text):
            team_ids.update(t['team_id'] for t in teams if t['slug'] == 'jets')
        if re.search(r'(?<![a-z0-9])ab(?![a-z0-9]|\s*[桌卓])', text):
            team_ids.update(t['team_id'] for t in teams if t['slug'] == 'abemas')
        event = re.search(r'(?<![a-z0-9])m(?:\s*[-_.·]?\s*league(?![a-z])|\s*联\s*赛|リーグ|l(?![a-z0-9]))', text)
        if re.search(r'(?<![a-z0-9])(?:ab|a\s*[/、&+和]\s*b)[桌卓]|黑白[桌卓]', text):
            tables.update('AB')
    result = {'dates': sorted(dates), 'tables': sorted(tables), 'rounds': sorted(rounds),
              'team_ids': sorted(team_ids), 'event_named': bool(event)}
    if not live:
        result['dual'] = bool(re.search(r'双屏|双桌|同时看两桌|[ab]\s*[/、&+和]\s*[ab][桌卓]|黑白[桌卓]|(?<![a-z])ab桌', text))
        result['excluded'] = bool(re.search(
            r'复盘|回顾|回顧|高光|集[锦錦]|精[华華]|切片|采[访訪]|インタビュー|幕后|ハイライト|ダイジェスト|最高位|女流名人战|鳳凰位決定戦|麻将最强战', compact))
    return result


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
    if len(found) in (1, 2) and len({m['table'] for m in found}) == 1:
        return 'table_metadata', [m['id'] for m in found]
    return 'ambiguous', [m['id'] for m in found]


def number(value, *, integer=False):
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not 0 <= value < 1e12:
        return None
    return value if not integer or isinstance(value, int) else None


def epoch(value):
    seconds = number(value, integer=True)
    return seconds if seconds and 1_000_000_000 <= seconds < 10_000_000_000 else None


def clock_seconds(value):
    if isinstance(value, str) and re.fullmatch(r'\d{1,4}:\d\d(?::\d\d)?', value):
        return sum(int(v) * 60 ** i for i, v in enumerate(reversed(value.split(':'))))
    return number(value)


def local_day(seconds):
    return datetime.fromtimestamp(seconds, CST).date().isoformat() if seconds else None


def show_key(value):
    return str(value) if re.fullmatch(r'[1-9]\d{0,18}', str(value)) else None


def watch_content(html):
    """Decode just the requested video's JSON object. Never evaluate JS or scan recommended videos."""
    match = re.search(r'window\.\$DATA\s*=\s*\{[^<]*?\bDATA\s*:\s*\{\s*content\s*:\s*', html)
    if match:
        try:
            obj, _ = json.JSONDecoder().raw_decode(html, match.end())
            if isinstance(obj, dict):
                return obj
        except ValueError:
            pass
    return None


def order_resources(resources, matches):
    days = {m['id']: m['date'] for m in matches}
    first = {}
    last = float('inf')
    for r in resources:
        key = (r['author'], r.get('show_id') or r['id'])
        first[key] = min(first.get(key, last), r.get('session_start') or r.get('start_time') or last)
    def key(r):
        group = (r['author'], r.get('show_id') or r['id'])
        return (r['kind'], days[r['match_ids'][0]], r['author'], first[group], group[1],
                r.get('start_time') or last, r['id'])
    resources.sort(key=key)


def completeness(expected, found, verified):
    if expected == 0 and not found:
        return 'generating'
    if not expected or found > expected:
        return 'unknown'
    if found < expected:
        return 'partial'
    return 'complete' if verified == expected else 'unverified'


def resolve_session(session, parts, matches):
    """Aggregate independent title clues only after checking the show and owner."""
    signals = [session['evidence']] if session.get('evidence') else []
    for part in parts:
        for source in ('archive', 'show', 'search', 'page'):
            if source in part:
                signals.append(part[source])
    evidence = {field: sorted({v for s in signals for v in s.get(field, [])})
                for field in ('dates', 'tables', 'team_ids', 'rounds', 'players')}
    evidence['event_named'] = any(s.get('event_named') for s in signals)
    day = session.get('day')
    if day:
        evidence['dates'] = sorted({day, *evidence['dates']})
    def outcome(confidence, reason, ids=None):
        return confidence, reason, ids or [], evidence
    if any(s.get('excluded') for s in signals):
        return outcome('non_target', 'excluded_program')
    if len(evidence['dates']) > 1 or len(evidence['rounds']) > 1:
        return outcome('conflict', 'date_or_round_conflict')
    if evidence['rounds'] and not session.get('evidence', {}).get('rounds') and any(
            p.get('page', {}).get('rounds') != evidence['rounds'] for p in parts):
        # A round mentioned in one part cannot turn all of its siblings into single-match resources.
        evidence['rounds'] = []
    if not evidence['dates']:
        return outcome('pending', 'missing_date')
    day = evidence['dates'][0]
    games = [m for m in matches if m['date'] == day]
    if not games:
        return outcome('non_target', 'outside_schedule')
    if any(s.get('dual') for s in signals):
        if not evidence['event_named'] or evidence['rounds']:
            return outcome('pending', 'ambiguous_dual')
        if not set(evidence['team_ids']) <= {p['team_id'] for m in games for p in m['players']}:
            return outcome('conflict', 'team_conflict')
        return outcome('confirmed', 'event_metadata', [m['id'] for m in games])
    if len(evidence['tables']) > 1:
        return outcome('conflict', 'table_change')
    # Only compare full names against announced lineups. Never infer a particular round.
    if evidence['players']:
        possible = []
        for table in {m['table'] for m in games}:
            lineup = [p for m in games if m['table'] == table and
                      (not evidence['rounds'] or m['round'] in evidence['rounds']) for p in m['players']]
            if all(p['id'] for p in lineup) and set(evidence['players']) <= {normalized(p['name']) for p in lineup}:
                possible.append(table)
        if len(possible) == 1 and evidence['event_named'] and not evidence['tables']:
            evidence['tables'] = possible
        if evidence['tables'] and all(p['id'] for m in games for p in m['players']) and evidence['tables'][0] not in possible:
            return outcome('conflict', 'player_conflict')
    status, ids = associate(evidence, games)
    if status == 'identity_conflict':
        return outcome('conflict', 'schedule_conflict')
    if status in PUBLISHED:
        return outcome('confirmed', status, ids)
    # Schedule exposes a JST day boundary, not kickoff. Evening is supporting evidence only.
    start = session.get('session_start')
    if (start and evidence['tables'] and ids and 16 <= datetime.fromtimestamp(start, CST).hour <= 20
            and session.get('show_id') and any(p.get('verified') for p in parts)):
        return outcome('high', 'missing_event_proof', ids)
    return outcome('pending', 'insufficient_evidence', ids)


class ReplayCollector:
    def __init__(self, args, fetch, commentators, rooms, matches, season, previous, state, now,
                 stopped=lambda: False):
        self.fetch, self.matches, self.season, self.now = fetch, matches, season, now
        self.stopped = stopped
        self.reviews = getattr(args, 'review_entries', {})
        self.teams = list({p['team_id']: p for m in matches for p in m['players']}.values())
        self.players = {normalized(p['name']) for m in matches for p in m['players']
                        if p['id'] and len(normalized(p['name'])) >= 3}
        self.authors = {c['name']: c['room_id'] for c in commentators}
        self.up = {name: str(rooms[rid]['up_id']) for name, rid in self.authors.items()
                   if rooms.get(rid, {}).get('up_id')}
        self.days = {m['id']: m['date'] for m in matches}
        self.game_days = set(self.days.values())
        self.today = args.date.isoformat()
        self.state = state if state.get('year') == season and state.get('version') == 1 else {}
        if (self.state.get('rooms', self.authors) != self.authors or
                any(self.state.get('up', {}).get(name, up) != up for name, up in self.up.items())):
            self.state = {}
        self.sessions = self.state.get('sessions', {})
        self.videos = self.state.get('videos', {})
        self.history_pages = getattr(args, 'history_pages', None) or (12 if getattr(args, 'season', False) else 1)
        self.search_pages = getattr(args, 'search_pages', 2)
        self.max_checks = getattr(args, 'max_page_checks', 60)
        self.max_shows = getattr(args, 'max_show_checks', 40)
        self.full_scan = (self.state.get('scan_day') != self.today or
                          self.state.get('scan_pages', 0) < self.history_pages)
        self.archive_seen = set()
        self.empty_archives = []
        self.checks = self.lookups = self.excluded = 0
        self.successful_sources = 0
        self.page_counts = {'archive': 0, 'search': 0}
        self.since = matches[0]['date']
        self.raw_titles = {}  # never written to replay-state.json, viewing.json or report.json
        self.recent = (args.date - timedelta(days=14)).isoformat()
        for part in self.videos.values():
            part.pop('legacy_day', None)
            if part.get('conflict') == 'source_identity':
                # A fresh lookup can resolve a prior disagreement, but the page must be checked again.
                part.pop('conflict')
                part['verified'] = False
                part['last_check'] = 'identity_unconfirmed'
        for r in previous:
            part = self.video(r['id'], r['author'], 'previous', r.get('show_id'))
            if part:
                part['legacy_day'] = self.days[r['match_ids'][0]]
                if epoch(r.get('start_time')):
                    part.setdefault('start_time', r['start_time'])

    def signal(self, title, segment=False):
        # The automatic bracket prefix describes the part, possibly after midnight.
        title = title if isinstance(title, str) else ''
        prefix = re.match(r'^【(20\d\d-\d{1,2}-\d{1,2})\s+\d+点场】', title or '') if segment else None
        result = identity(title[prefix.end():] if prefix else title, self.season, self.teams)
        if prefix:
            try:
                result['part_day'] = datetime.strptime(prefix[1], '%Y-%m-%d').date().isoformat()
            except ValueError:
                result['excluded'] = True
        compact = normalized(title)
        result['players'] = sorted(name for name in self.players if name in compact)
        return result

    def video(self, vid, author, source, sid=None):
        if not isinstance(vid, str) or not re.fullmatch('[a-zA-Z0-9]{1,64}', vid):
            return None
        part = self.videos.setdefault(vid, {'id': vid, 'author': author, 'sources': []})
        if part['author'] != author or (sid and part.get('show_id') not in (None, sid)):
            part['conflict'] = 'source_identity'
            return None
        if sid:
            part['show_id'] = sid
        if source not in part['sources']:
            part['sources'].append(source)
        return part

    def session(self, author, sid):
        key = self.authors[author] + '/' + sid
        return self.sessions.setdefault(key, {'author': author, 'show_id': sid})

    def parts(self, session):
        return [p for p in self.videos.values() if p['author'] == session['author']
                and p.get('show_id') == session['show_id']]

    def archive_row(self, name, row):
        sid = show_key(row.get('show_id'))
        times = identity(row.get('time'), self.season, [])['dates']
        day = times[0] if len(times) == 1 else None
        if day and day < self.since:
            return day
        if sid:
            session = self.session(name, sid)
            self.archive_seen.add((name, sid))
            self.raw_titles[name, sid] = row.get('title', '')
            session['evidence'] = self.signal(self.raw_titles[name, sid])
            if day:
                session['day'] = day
                session['archive_date'] = True
                time = row.get('time_format')
                if isinstance(time, str) and re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', time):
                    session['session_start'] = int(datetime.fromisoformat(day+'T'+time).replace(tzinfo=CST).timestamp())
            expected = number(row.get('re_num'), integer=True)
            if expected is not None:
                if session.get('expected') != expected:
                    session.pop('lookup_at', None)
                session['expected'] = expected
            duration = clock_seconds(row.get('replay_duration'))
            if duration:
                session['duration'] = duration
        for video in row.get('video_list') or []:
            if not isinstance(video, dict) or normalized(video.get('author')) != normalized(name):
                continue
            part = self.video(video.get('hash_id'), name, 'archive', sid)
            if part:
                part['archive'] = self.signal(video.get('title', ''), True)
                part['listed_start'] = epoch(video.get('start_time'))
                part['listed_duration'] = clock_seconds(video.get('video_str_duration'))
        return day

    def archive(self, name, up):
        seen = set()
        reason = 'page_limit'
        oldest = None
        for page in range(1, (self.history_pages if self.full_scan else 1) + 1):
            url = CENTER + 'authorShowVideoList?' + urlencode({'up_id': up, 'page': page, 'limit': 30})
            rows = self.fetch(url, field='list')
            if rows is None:
                return False
            self.successful_sources += 1
            self.page_counts['archive'] += 1
            if not rows and page == 1 and any(s['author'] == name for s in self.sessions.values()):
                self.empty_archives.append(name)
                return False
            keys = {(show_key(r.get('show_id')), tuple(str(v.get('hash_id')) for v in r.get('video_list') or []
                                                      if isinstance(v, dict))) for r in rows}
            if not keys - seen:
                reason = 'repeated_page' if rows else 'empty_page'
                break
            seen.update(keys)
            days = [self.archive_row(name, row) for row in rows]
            oldest = min((d for d in [oldest, *days] if d), default=None)
            if any(d and d < self.since for d in days):
                reason = 'before_season'
                break
        if self.full_scan:
            self.state.setdefault('archive_progress', {})[name] = {
                'at': self.now, 'pages': page, 'oldest': oldest, 'stop': reason}
        return True

    def mixed_program(self, session):
        # Some hosts changed the room name to a review after broadcasting the games.
        # Inspect these parts for the private audit only. The exclusion still applies.
        start = session.get('session_start')
        return (session.get('day') in self.game_days and start and
                16 <= datetime.fromtimestamp(start, CST).hour <= 20 and
                (session.get('evidence', {}).get('tables') or session.get('evidence', {}).get('team_ids')))

    def supplement(self):
        def priority(s):
            return (s.get('day', '') < self.recent,
                    s.get('lookup_at', 0), -(s.get('session_start') or 0))
        for session in sorted(self.sessions.values(), key=priority):
            if self.stopped() or self.lookups >= self.max_shows:
                break
            name, sid = session['author'], session['show_id']
            parts = self.parts(session)
            available = [p for p in parts if not p.get('conflict') and p.get('last_check') not in ('unavailable', 'not_replay')]
            if (name not in self.up or not available or session.get('expected') == len(available)
                    or (session.get('day') and session['day'] not in self.game_days)
                    or (session.get('evidence', {}).get('excluded') and not self.mixed_program(session))):
                continue
            delay = 1800 if session.get('day', '') >= self.recent else 86400
            if self.now - session.get('lookup_at', 0) < delay:
                continue
            seed = next((p for p in available if 'archive' in p), available[0])
            url = CENTER + 'getShowReplayList?' + urlencode({'vid': seed['id'], 'up_id': self.up[name]})
            rows = self.fetch(url, field='list', optional=True)
            if self.stopped():
                break  # Budget skipped this lookup, do not defer it for another day.
            self.lookups += 1
            session['lookup_at'] = self.now
            if rows is None:
                continue
            for row in rows:
                if show_key(row.get('show_id')) != sid or normalized(row.get('nickname')) != normalized(name):
                    session['foreign_rows'] = True
                    continue
                part = self.video(row.get('hash_id'), name, 'show', sid)
                if part:
                    part['show'] = self.signal(row.get('title', ''), True)
                    part['show_duration'] = clock_seconds(row.get('video_duration'))

    def search(self, name):
        if not self.search_pages:
            return
        missing = [s for s in self.sessions.values() if s['author'] == name and
                   not s.get('evidence', {}).get('excluded') and len(self.parts(s)) < (s.get('expected') or 1)
                   and (s.get('lookup_at') == self.now or not self.parts(s))]
        last_search = self.state.setdefault('search_at', {})
        if not self.full_scan and name in self.up:
            interval = 1800 if any(s.get('day', '') >= self.recent for s in missing) else 86400
            if not missing or self.now - last_search.get(name, 0) < interval:
                return
        last_search[name] = self.now
        seen = set()
        for page in range(1, (self.search_pages if missing or name not in self.up else 1) + 1):
            url = SEARCH + 'searchVideo?' + urlencode({'kw': name, 'page': page, 'pageSize': 30})
            rows = self.fetch(url, field='relateVideo', optional=True)
            if rows is None:
                return
            self.page_counts['search'] += 1
            fresh, days = False, []
            for row in rows:
                if normalized(row.get('owner')) != normalized(name) or str(row.get('roomId')) != self.authors[name]:
                    continue
                if row.get('upId') and name in self.up and row['upId'] != self.up[name]:
                    continue
                vid = row.get('hashId')
                if not isinstance(vid, str) or vid in seen:
                    continue
                fresh = True
                seen.add(vid)
                evidence = self.signal(row.get('title', ''), True)
                day = evidence.get('part_day') or next(iter(evidence['dates']), None)
                if day:
                    days.append(day)
                    if day < self.since:
                        continue
                part = self.video(vid, name, 'search')
                if not part:
                    continue
                part['search'] = evidence
                part['short'] = row.get('isShort') in (True, 1, '1')
                if isinstance(row.get('uploadDate'), str):
                    try:
                        part['upload_date'] = date.fromisoformat(row['uploadDate']).isoformat()
                    except ValueError:
                        pass  # localized upload labels are not calendar dates
                part['search_duration'] = number(row.get('durationData'))
            target = min((s.get('day') or self.since for s in missing), default=self.since)
            if not fresh or (days and max(days) < target):
                break

    def due(self, part):
        sid = part.get('show_id')
        session = self.session(part['author'], sid) if sid else {}
        signals = [part.get(k, {}) for k in ('archive', 'show', 'search')] + [session.get('evidence', {})]
        legacy = part.get('legacy_day')
        if not legacy and (part.get('short') or (any(s.get('excluded') for s in signals)
                                                and not self.mixed_program(session))):
            self.excluded += 1
            return None
        if not legacy and session.get('day') not in self.game_days and not part.get('attempt_at') and not any(
                                  s.get('event_named') or s.get('tables') or s.get('team_ids') or
                                  s.get('players') for s in signals):
            return None
        day = session.get('day') or legacy or next((s.get('part_day') or s['dates'][0] for s in signals
                                                     if s.get('part_day') or s.get('dates')), self.today)
        checked = part.get('attempt_at', 0)
        if part.get('last_check') in ('request_failed', 'structure_changed'):
            interval = 3600
        elif part.get('verified') and not part.get('conflict'):
            interval = 14 * 86400 if legacy and part.get('start_time') else 86400
        else:
            interval = 1800 if day >= (date.fromisoformat(self.today) - timedelta(days=2)).isoformat() else 86400
        if self.now - checked < interval:
            return None
        recent_show = day >= self.recent and session.get('session_start')
        ordinal = -date.fromisoformat(day).toordinal()
        return (not recent_show, bool(checked), ordinal if recent_show else 0,
                bool(legacy), checked, ordinal, part['id'])

    def check(self, part):
        vid, name = part['id'], part['author']
        html = self.fetch(WATCH + vid, watch=True, optional=True)
        if html is None:  # skipped due to a block or budget
            return
        self.checks += 1
        part['attempt_at'] = self.now
        if html is False:
            part['last_check'] = 'request_failed'
            return
        if html in (404, 410):
            part['last_check'] = 'unavailable'
            part['verified'] = False
            return
        content = watch_content(html)
        if (not content or not isinstance(content.get('title'), str) or
                not all(content.get(k) for k in ('hash_id', 'author', 'room_id', 'up_id', 'show_id', 'title'))):
            part['last_check'] = 'structure_changed'
            return
        sid = show_key(content['show_id'])
        start = epoch(content.get('start_time'))
        if (content['hash_id'] != vid or normalized(content['author']) != normalized(name)
                or str(content['room_id']) != self.authors[name] or content['up_id'] != self.up.get(name)
                or not sid or part.get('show_id', sid) != sid
                or (start and part.get('listed_start') and start != part['listed_start'])):
            part.update(last_check='identity_unconfirmed', conflict='page_identity', verified=False)
            return
        if content.get('is_short') in (True, 1, '1') or str(content.get('is_replay')) == '0':
            part.update(last_check='not_replay', verified=False)
            return
        page = self.signal(content.get('title', ''), True)
        session = self.session(name, sid)
        inferred = page.get('part_day') or local_day(start)
        if not session.get('archive_date') and inferred:
            session['day'] = min(session.get('day', inferred), inferred)
        day = session.get('day')
        if start and session.get('session_start', start) > start + 60:
            part.update(last_check='identity_unconfirmed', conflict='before_session', verified=False)
            return
        if start and page.get('part_day') not in (None, day, local_day(start)):
            part.update(last_check='identity_unconfirmed', conflict='part_date', verified=False)
            return
        if day and start and local_day(start) != day:
            following = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
            if local_day(start) != following or datetime.fromtimestamp(start, CST).hour >= 8:
                part.update(last_check='identity_unconfirmed', conflict='part_date', verified=False)
                return
        if part.get('conflict') != 'source_identity':
            part.pop('conflict', None)
        part.update(show_id=sid, page=page, verified=True, last_check='metadata_consistent', verified_at=self.now,
                    start_time=start or part.get('start_time'), created_at=epoch(content.get('create_time')),
                    duration=number(content.get('video_duration')))
        if 'page' not in part['sources']:
            part['sources'].append('page')

    def collect(self):
        scans = [self.archive(name, up) for name, up in self.up.items()]
        if all(scans) and len(scans) == len(self.authors):
            self.state['scan_day'] = self.today
            self.state['scan_pages'] = self.history_pages
        self.supplement()
        for name in self.authors:
            self.search(name)
        queue = sorted(k for p in self.videos.values() if p['author'] in self.up and (k := self.due(p)) is not None)
        for *_, vid in queue[:self.max_checks]:
            if self.stopped():
                break
            self.check(self.videos[vid])
        self.state.update(version=1, year=self.season, sessions=self.sessions, videos=self.videos,
                          rooms=self.authors, up={**self.state.get('up', {}), **self.up})
        return self.results()

    def review_decision(self, key, session, evidence, valid):
        entry = self.reviews.get(key)
        if not entry:
            return None
        if (entry.get('date') != session.get('day') or evidence['tables'] != [entry.get('table')]
                or entry.get('up_id') != self.state['up'].get(session['author'])
                or session.get('expected') != len(valid) or not valid
                or sorted(p['id'] for p in valid) != sorted(entry['ids'])
                or any(not p.get('start_time') for p in valid)):
            return 'pending'
        return entry['decision']

    def results(self):
        observed, published, summary = [], [], []
        for key, s in self.sessions.items():
            parts = self.parts(s)
            valid = [p for p in parts if p.get('verified') and not p.get('conflict')]
            confidence, reason, ids, evidence = resolve_session(s, valid, self.matches)
            # A verified sibling must not be posted under a table contradicted by the
            # same show's archive or segment list while the other pages are queued.
            if confidence == 'confirmed' and len(valid) < len(parts):
                check, why, _, combined = resolve_session(s, parts, self.matches)
                if check == 'conflict' or why == 'excluded_program':
                    confidence, reason, ids, evidence = check, why, [], combined
            # The watch budget can reach an archive seed before the show budget
            # reaches its siblings. Their table labels can contradict that seed.
            if (confidence == 'confirmed' and (s.get('expected') or 0) > len(parts)
                    and not s.get('lookup_at')):
                confidence, reason, ids = 'pending', 'awaiting_show_lookup', []
            review = None
            if (confidence == 'high' and reason == 'missing_event_proof' and len(valid) == len(parts)
                    and not evidence['rounds']):
                review = self.review_decision(key, s, evidence, valid)
                if review == 'confirm':
                    confidence, reason = 'confirmed', 'table_metadata'
                elif review == 'reject':
                    confidence, reason, ids = 'non_target', 'review_rejected', []
            was_reviewed = s.get('assessment', {}).get('review') == 'confirm'
            scope = sorted({m['table'] for m in self.matches if m['id'] in ids})
            s['assessment'] = {'confidence': confidence, 'reason': reason, 'tables': scope or evidence['tables'],
                               'mixed': bool(reason == 'excluded_program' and self.mixed_program(s)), 'review': review}
            linked = 0
            for p in parts:
                status = p.get('last_check', 'not_checked')
                if (p.get('conflict') or (p.get('verified') and (confidence == 'conflict' or reason == 'excluded_program'))
                        or reason == 'review_rejected' or (was_reviewed and confidence != 'confirmed')):
                    status = 'identity_unconfirmed'
                if (p['author'] in self.up and p in valid and confidence == 'confirmed' and status not in
                        ('identity_unconfirmed', 'unavailable', 'not_replay')):
                    linked += 1
                    resource = {'kind': 'replay', 'id': p['id'], 'author': p['author'], 'url': WATCH + p['id'],
                                'status': reason, 'match_ids': ids, 'show_id': s['show_id'],
                                'page_status': 'metadata_consistent',
                                'granularity': {'event_metadata': 'event_session', 'match_metadata': 'match'}.get(
                                    reason, 'recording_part'),
                                'evidence': evidence}
                    for field, value in [('start_time', p.get('start_time')), ('session_start', s.get('session_start')),
                                         ('duration', p.get('duration') or p.get('show_duration') or p.get('search_duration')
                                          or p.get('listed_duration')), ('upload_date', p.get('upload_date') or
                                          local_day(p.get('created_at')))]:
                        if value is not None:
                            resource[field] = value
                    published.append(resource)
                observed.append({'kind': 'replay', 'id': p['id'], 'status': reason, 'page_status': status})
            summary.append({'author': s['author'], 'show_id': s['show_id'], 'day': s.get('day'),
                            'in_archive': (s['author'], s['show_id']) in self.archive_seen,
                            'session_start': s.get('session_start'), 'replay_duration': s.get('duration'),
                            'expected': s.get('expected'), 'found': len(parts), 'verified': len(valid),
                            'linked': linked, 'confidence': confidence, 'reason': reason, 'review': review, 'evidence': evidence,
                            'conflicts': [p['conflict'] for p in parts if p.get('conflict')],
                            'completeness': completeness(s.get('expected'), len(parts), len(valid)),
                            'ids': [p['id'] for p in parts]})
        for p in self.videos.values():
            if not p.get('show_id'):
                excluded = p.get('short') or any(p.get(k, {}).get('excluded') for k in ('archive', 'search'))
                observed.append({'kind': 'replay', 'id': p['id'],
                                 'status': 'excluded_program' if excluded else 'unassigned',
                                 'page_status': p.get('last_check', 'not_checked')})
        return published, observed, summary
