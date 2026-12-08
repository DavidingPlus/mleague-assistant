"""Phase 1 metadata experiment. Raw captures stay under ignored output/."""

import argparse
from collections import Counter
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import time
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from bs4 import BeautifulSoup
from yt_dlp import YoutubeDL
from yt_dlp.extractor.abematv import AbemaTVTitleIE

JST = timezone(timedelta(hours=9))
OFFICIAL = 'https://m-league.jp/api/mleague/data?kind=games'
MYNAVI = 'https://news.mynavi.jp/top/entertainment/entertainment/m_league/'


class MetadataIE(AbemaTVTitleIE):
    def _download_json(self, url, *args, **kwargs):
        parsed = urlsplit(url)
        allowed = (parsed.path == '/v1/users' or parsed.path == '/v1/timetable/dataSet'
                   or re.fullmatch(r'/v1/video/series/444-1(?:/programs)?', parsed.path)
                   or re.fullmatch(r'/v1/video/programs/444-1_[\w-]+', parsed.path))
        if parsed.hostname != 'api.abema.io' or not allowed:
            raise ValueError('Only anonymous authorization and metadata endpoints are allowed')
        data, response = self._download_json_handle(url, *args, **kwargs)
        self.last_http_status = response.status
        return data


def normalized(value):
    return re.sub(r'\s+', '', value or '')


def program_delta(before, after):
    return {'added_ids': sorted(set(after) - set(before)), 'removed_ids': sorted(set(before) - set(after))}


def blocking_issues(issues):
    return [issue for issue in issues if issue.get('severity') != 'warning']


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def local_date(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00')).astimezone(JST).date().isoformat()


def replay_identity(program, year, team_names):
    # Episode numbers and pNNN identify videos, not the date/table/round of a match.
    if program.get('episodeGroupId') != '444-1_eg0':
        return None
    m = re.match(r'^【(\d{1,2})/(\d{1,2}) 第([12])試合】', program.get('episode', {}).get('title', ''))
    if not m:
        return None
    month, day, number = map(int, m.groups())
    teams = {team_names[normalized(v)] for v in program.get('credit', {}).get('casts', []) if normalized(v) in team_names}
    if len(teams) != 4:
        return None
    return date(year + (month < 7), month, day).isoformat(), number, teams


def candidates(matches, day, number, teams):
    return [m for m in matches if m['date'] == day and (number is None or m['round'] == number)
            and {p['team_id'] for p in m['players']} == teams]


class Capture:
    def __init__(self, directory, offline):
        self.directory = directory
        self.offline = offline
        self.requests = []

    def get(self, name, url, api=None, endpoint=None, query=None):
        path = self.directory / 'raw' / (name + '.txt')
        if self.offline:
            return path.read_text(encoding='utf-8')
        started = datetime.now(timezone.utc).isoformat()
        status = None
        try:
            time.sleep(0.2)
            if api is not None:
                payload = api._call_api(endpoint, '444-1', query=query)
                body = json.dumps(payload, ensure_ascii=False)
                status = api.last_http_status
            else:
                with urlopen(Request(url, headers={'User-Agent': 'MLeagueAssistant-Phase1/0.1'}), timeout=25) as response:
                    status = response.status
                    body = response.read().decode('utf-8')
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding='utf-8')
            self.requests.append({'name': name, 'url': url, 'requested_at': started, 'http_status': status,
                                  'sha256': hashlib.sha256(body.encode()).hexdigest()})
            return body
        except Exception as error:
            cause = getattr(error, 'cause', error)
            self.requests.append({'name': name, 'url': url, 'requested_at': started,
                                  'http_status': getattr(cause, 'status', getattr(cause, 'code', status)),
                                  'error_type': type(error).__name__})
            raise
        finally:
            dump(self.directory / 'requests.json', self.requests)

    def json(self, name, url, **kwargs):
        return json.loads(self.get(name, url, **kwargs))


def parse_x(html, roster):
    announcements = []
    soup = BeautifulSoup(html, 'html.parser')
    for article in soup.select('article'):
        body = article.select_one('[lang="ja"]')
        if body is None:
            continue
        text = body.get_text('', strip=False).replace('\ufe0f', '').replace('\u20e3', '')
        number = re.search(r'第([12])試合の出場選手発表', text)
        day = re.search(r'(\d{1,2})/(\d{1,2})\(', text)
        season = re.search(r'(20\d{2})-\d{2}', text)
        link = article.select_one('a[href^="/m_league_/status/"]')
        seats = re.findall(r'([東南西北])家[：:]\s*#([^\s#]+)', text)
        if not (number and day and season and link and len(seats) == 4 and len({s[0] for s in seats}) == 4):
            continue
        players = []
        for seat, name in seats:
            found = [p for p in roster if normalized(p['name']) == normalized(name)]
            if len(found) != 1:
                break
            players.append({**found[0], 'seat': seat})
        if len(players) != 4:
            continue
        month, day_of_month = map(int, day.groups())
        timestamp = re.search(r'"timestamp":(\d{13})', str(article))
        announcements.append({'date': date(int(season[1]) + (month < 7), month, day_of_month).isoformat(),
                              'round': int(number[1]), 'players': sorted(players, key=lambda p: p['team_id']),
                              'source': 'https://x.com' + link['href'],
                              'published_at': datetime.fromtimestamp(int(timestamp[1]) / 1000, timezone.utc).isoformat() if timestamp else None})
    return announcements


def parse_mynavi(html, team_names):
    rows = []
    for section in BeautifulSoup(html, 'html.parser').select('.mleague-schedule'):
        heading = section.select_one('.mleague-schedule__header__title')
        day = re.search(r'\d{4}\.\d{2}\.\d{2}', heading.get_text()) if heading else None
        if not day:
            continue
        for game in section.select('.mleague-game'):
            heading = game.select_one('.mleague-game__header__title')
            number = re.fullmatch(r'第([12])試合', heading.get_text(strip=True)) if heading else None
            players = []
            for item in game.select('.mleague-entry__names'):
                team, player = item.select_one('.mleague-entry__team'), item.select_one('.mleague-entry__player')
                team_id = team_names.get(normalized(team.get_text())) if team else None
                if team_id:
                    players.append({'team_id': team_id, 'name': normalized(player.get_text()) or None if player else None})
            if number and len(players) == 4:
                rows.append({'date': day[0].replace('.', '-'), 'round': int(number[1]),
                             'players': sorted(players, key=lambda p: p['team_id']), 'source': MYNAVI})
    return rows


def run(args):
    directory = Path(args.output) if args.output else Path(__file__).parent / 'output' / args.date.isoformat()
    capture = Capture(directory, args.offline)
    metrics, issues = {}, []
    start, end = args.date - timedelta(days=7), args.date + timedelta(days=7)
    official = capture.json('official_games', OFFICIAL)
    if official.get('stale') is not False or official.get('mode') != 'api':
        raise ValueError('Official source is stale or in fallback mode; no sample generated')
    season = official['season']
    year = season['year']
    teams = {p['teamId']: {'id': p['teamId'], 'name': p['team'], 'slug': p['slug']}
             for g in official['games'] for p in g['players']}
    team_names = {normalized(t['name']): t['id'] for t in teams.values()}
    portraits = capture.json('portraits', 'https://m-league.jp/team-player-assets.json')
    roster = []
    for team in sorted(teams.values(), key=lambda t: t['id']):
        url = 'https://m-league.jp/api/mleague/team?' + urlencode({'slug': team['slug']})
        data = capture.json('team_' + team['slug'], url)
        if data['season']['id'] != season['id']:
            raise ValueError('Roster season mismatch')
        roster += [{'id': p['id'], 'name': normalized(p['name']), 'team_id': team['id']} for p in data['players']]
    canonical = {(p['team_id'], p['name']): p['id'] for p in roster}
    matches = []
    id_drift = []
    for game in official['games']:
        day = local_date(game['date'])
        if not start.isoformat() <= day <= end.isoformat():
            continue
        if game['desk'] not in (0, 1) or game['no'] not in (1, 2) or len(game['players']) != 4:
            raise ValueError('Unsupported table, round or player count')
        players = []
        for p in game['players']:
            name = normalized(p.get('name')) or None
            player_id = canonical.get((p['teamId'], name))
            if name and not player_id:
                raise ValueError('Unknown player in official roster')
            if name and p.get('playerId') != player_id:
                id_drift.append(game['id'])
            players.append({'team_id': p['teamId'], 'id': player_id, 'name': name})
        matches.append({'id': game['id'], 'date': day, 'season_id': season['id'], 'phase': season['phase'],
                        'table': 'AB'[game['desk']], 'round': game['no'], 'start_at': None,
                        'time_status': 'unconfirmed', 'players': sorted(players, key=lambda p: p['team_id']),
                        'lineup_status': 'announced' if all(p['name'] for p in players) else 'pending',
                        'lineup_sources': [OFFICIAL], 'replay': None, 'broadcast': None,
                        'replay_status': 'not_observed', 'broadcast_status': 'not_observed'})
    if len({m['id'] for m in matches}) != len(matches):
        raise ValueError('Duplicate official match IDs')
    metrics.update(official_total=len(official['games']), roster_players=len(roster), teams=len(teams),
                   portrait_names=len(portraits), player_id_drift_matches=len(set(id_drift)))

    # Keep yt-dlp private methods confined to this experiment; never call extract_info.
    with YoutubeDL({'quiet': True, 'cachedir': False, 'socket_timeout': 25, 'retries': 0}) as ydl:
        ie = MetadataIE(ydl)
        def api(name, endpoint, query=None):
            url = 'https://api.abema.io/' + endpoint
            if query:
                url += '?' + urlencode(query)
            return capture.json(name, url, api=ie, endpoint=endpoint, query=query)
        try:
            series = api('series', 'v1/video/series/444-1')
            abema_season = next(s for s in series['seasons'] if s['name'] == f'{year}-{str(year + 1)[-2:]}')
            programs, page_sizes = [], []
            # A bounded full scan checks completeness; the list has no verified updated-since filter.
            for offset in range(0, 10000, 100):
                query = {'seriesVersion': series['version'], 'seasonId': abema_season['id'],
                         'offset': offset, 'limit': 100, 'order': 'seq'}
                page = api(f'programs_{offset}', 'v1/video/series/444-1/programs', query)['programs']
                programs += page
                page_sizes.append(len(page))
                if len(page) < 100:
                    break
            else:
                raise ValueError('Pagination limit reached')
            if len({p['id'] for p in programs}) != len(programs):
                raise ValueError('Overlapping pages')
            # Repeat a page to verify stable IDs; this is not a temporal incremental-update test.
            again = api('programs_repeat', 'v1/video/series/444-1/programs',
                        {'seriesVersion': series['version'], 'seasonId': abema_season['id'], 'offset': 0, 'limit': 100, 'order': 'seq'})
            metrics['repeat_page_equal'] = [p['id'] for p in again['programs']] == [p['id'] for p in programs[:100]]
            metrics.update(abema_season=abema_season['id'], page_sizes=page_sizes,
                           total_programs=len(programs), episode_groups=dict(Counter(p.get('episodeGroupId') for p in programs)))
            state_path = directory / 'program-ids.json'
            current_ids = [p['id'] for p in programs]
            previous = json.loads(state_path.read_text(encoding='utf-8')) if state_path.exists() else None
            # shortcut: ID deltas miss same-ID edits; add payload hashes for a production incremental collector.
            metrics['program_delta'] = program_delta(previous['ids'], current_ids) if previous else None
            if not args.offline:
                dump(state_path, {'ids': current_ids})
            for p in programs:
                identity = replay_identity(p, year, team_names)
                if identity is None:
                    continue
                day, number, ids = identity
                if not start.isoformat() <= day <= end.isoformat():
                    continue
                found = candidates(matches, day, number, ids)
                if len(found) != 1 or found[0]['replay']:
                    issues.append({'kind': 'replay_ambiguous', 'program_id': p['id'], 'date': day})
                    continue
                detail = api('episode_' + p['id'], 'v1/video/programs/' + p['id'])
                if replay_identity(detail, year, team_names) != identity:
                    issues.append({'kind': 'replay_detail_mismatch', 'program_id': p['id']})
                    continue
                found[0]['replay'] = {'id': p['id'], 'url': 'https://abema.tv/video/episode/' + p['id']}
                found[0]['replay_status'] = 'metadata_confirmed'
            timetable = api('timetable', 'v1/timetable/dataSet', {'debug': 'false'})
            metrics['epg_available_dates'] = timetable['availableDates']
            for slot in timetable['slots']:
                if slot['channelId'] not in ('mahjong', 'mahjong-2') or not slot.get('mark', {}).get('live'):
                    continue
                if slot.get('displaySeriesId') != '444-1' or f'Mリーグ{year}-{str(year + 1)[-2:]}' not in slot.get('highlight', ''):
                    continue
                day = datetime.fromtimestamp(slot['startAt'], JST).date().isoformat()
                if not start.isoformat() <= day <= end.isoformat():
                    continue
                names = slot.get('detailHighlight', '').split(' vs ')
                ids = {team_names[normalized(n)] for n in names if normalized(n) in team_names}
                found = candidates(matches, day, None, ids) if len(ids) == 4 else []
                if len(found) != 2 or {m['round'] for m in found} != {1, 2}:
                    issues.append({'kind': 'broadcast_team_conflict', 'date': day, 'slot_id': slot['id'],
                                   'channel_id': slot['channelId'], 'team_ids': sorted(ids)})
                    continue
                for m in found:
                    m['broadcast'] = {'id': slot['id'], 'channel_id': slot['channelId'],
                                      'url': f'https://abema.tv/channels/{slot["channelId"]}/slots/{slot["id"]}',
                                      'start_at': datetime.fromtimestamp(slot['startAt'], JST).isoformat()}
                    m['broadcast_status'] = 'metadata_confirmed'
                    if m['round'] == 1:
                        m['start_at'] = m['broadcast']['start_at']
                        m['time_status'] = 'broadcast_start'
            for issue in issues:
                if issue['kind'] == 'broadcast_team_conflict':
                    for m in matches:
                        if m['date'] == issue['date'] and not m['broadcast']:
                            m['broadcast_status'] = 'source_conflict'
        except Exception as error:
            issues.append({'kind': 'abema_probe_failed', 'error_type': type(error).__name__})

    checks = []
    try:
        announcements = parse_x(capture.get('x', 'https://x.com/m_league_'), roster)
        if not announcements:
            raise ValueError('No announcements parsed; this is not proof of an unpublished lineup')
        metrics['x_announcements'] = len(announcements)
        for row in announcements:
            found = candidates(matches, row['date'], row['round'], {p['team_id'] for p in row['players']})
            equal = len(found) == 1 and {(p['team_id'], p['name']) for p in found[0]['players']} == {(p['team_id'], p['name']) for p in row['players']}
            checks.append({'source': row['source'], 'date': row['date'], 'round': row['round'], 'equal': equal,
                           'published_at': row['published_at']})
            if equal:
                found[0]['lineup_sources'].append(row['source'])
        dump(directory / 'announcements.json', announcements)
    except Exception as error:
        # X supplements the official lineup; an unavailable feed does not invalidate other sources.
        issues.append({'kind': 'x_probe_failed', 'severity': 'warning', 'error_type': type(error).__name__})
    try:
        rows = parse_mynavi(capture.get('mynavi', MYNAVI), team_names)
        if not rows:
            raise ValueError('No schedule rows parsed')
        metrics['mynavi_rows'] = len(rows)
        for row in rows:
            found = candidates(matches, row['date'], row['round'], {p['team_id'] for p in row['players']})
            equal = len(found) == 1 and {(p['team_id'], p['name']) for p in found[0]['players']} == {(p['team_id'], p['name']) for p in row['players']}
            checks.append({'source': MYNAVI, 'date': row['date'], 'round': row['round'], 'equal': equal})
        dump(directory / 'mynavi.json', rows)
    except Exception as error:
        issues.append({'kind': 'mynavi_probe_failed', 'error_type': type(error).__name__})
    for m in matches:
        if m['lineup_status'] != 'announced':
            continue
        url = f'https://mj-news.net/mleague/games/{m["date"]}-{m["table"].lower()}{m["round"]}'
        try:
            soup = BeautifulSoup(capture.get('watch_' + m['id'], url), 'html.parser')
            panel = soup.select_one('.mjw-ml > section.panel')
            names = sorted(normalized(n.get_text()) for n in panel.select('.vseats .pname, .gres .pname')) if panel else []
            title = soup.select_one('h1.entry-title')
            identity = re.search(r'(\d{4})年(\d+)月(\d+)日.*第([12])試合（(麻雀(?:2)?ch)）', title.get_text()) if title else None
            expected_channel = '麻雀ch' if m['table'] == 'A' else '麻雀2ch'
            identity_equal = bool(identity and date(*map(int, identity.groups()[:3])).isoformat() == m['date']
                                  and int(identity[4]) == m['round'] and identity[5] == expected_channel)
            equal = identity_equal and len(names) == 4 and names == sorted(p['name'] for p in m['players'])
            checks.append({'source': url, 'match_id': m['id'], 'equal': equal})
        except Exception as error:
            issues.append({'kind': 'watch_probe_failed', 'match_id': m['id'], 'error_type': type(error).__name__})
    metrics['cross_checks'] = checks
    for check in checks:
        if not check['equal']:
            issues.append({'kind': 'cross_check_failed', 'source': check['source']})
    resources = {r['url']: r['id'] for m in matches for r in (m['broadcast'], m['replay']) if r}
    page_checks = []
    for url, resource_id in sorted(resources.items()):
        try:
            soup = BeautifulSoup(capture.get('page_' + resource_id, url), 'html.parser')
            canonical = soup.select_one('link[rel="canonical"]')
            equal = bool(canonical and urlsplit(canonical.get('href', '')).path == urlsplit(url).path)
            region_restricted = 'このサービスはお住まいの地域からはご利用になれません' in soup.get_text()
            status = 'region_restricted' if region_restricted else 'canonical_confirmed' if equal else 'unrecognized'
            page_checks.append({'url': url, 'status': status})
            if status == 'unrecognized':
                issues.append({'kind': 'viewing_page_failed', 'resource_id': resource_id})
        except Exception as error:
            issues.append({'kind': 'viewing_page_failed', 'resource_id': resource_id, 'error_type': type(error).__name__})
    metrics['page_checks'] = page_checks
    metrics['window_matches'] = len(matches)
    metrics['replay_matches'] = sum(m['replay'] is not None for m in matches)
    metrics['broadcast_matches'] = sum(m['broadcast'] is not None for m in matches)
    metrics['pending_lineups'] = sum(m['lineup_status'] == 'pending' for m in matches)
    metrics['dates'] = dict(sorted(Counter(m['date'] for m in matches).items()))
    captured_at = json.loads((directory / 'requests.json').read_text(encoding='utf-8'))[0]['requested_at']
    metrics['official_snapshot_age_seconds'] = round((datetime.fromisoformat(captured_at)
        - datetime.fromisoformat(official['fetchedAt'].replace('Z', '+00:00'))).total_seconds(), 3)
    sample = {'schema': 'phase1-experiment-1', 'reference_date': args.date.isoformat(),
              'window': {'from': start.isoformat(), 'to': end.isoformat()},
              'captured_at': captured_at,
              'source_fetched_at': official['fetchedAt'], 'teams': sorted(teams.values(), key=lambda t: t['id']),
              'matches': sorted(matches, key=lambda m: (m['date'], m['table'], m['round']))}
    dump(directory / 'viewing.json', sample)
    dump(directory / 'report.json', {'metrics': metrics, 'issues': issues})
    print(json.dumps({k: v for k, v in metrics.items() if k not in ('cross_checks', 'page_checks')}, ensure_ascii=False, indent=2))
    print('Cross-check failures:', sum(not c['equal'] for c in checks),
          'Issues:', len(issues), 'Blocking issues:', len(blocking_issues(issues)))
    print(json.dumps({'issues': issues}, ensure_ascii=False, indent=2))
    print('Output:', directory)
    return 1 if any(i['kind'].endswith('_failed') for i in blocking_issues(issues)) else 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--date', type=date.fromisoformat, default=datetime.now(JST).date())
    parser.add_argument('--output')
    parser.add_argument('--offline', action='store_true', help='Replay local raw captures without network requests')
    raise SystemExit(run(parser.parse_args()))
