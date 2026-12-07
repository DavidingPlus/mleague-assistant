"""Check the optional historical metadata archive without extracting result fields."""

import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
from urllib.request import urlopen
import zipfile

from probe import Capture, dump, normalized


def run(args):
    directory = Path(__file__).parent / 'output' / args.date.isoformat()
    sample = json.loads((directory / 'viewing.json').read_text(encoding='utf-8'))
    capture = Capture(directory / 'history', args.offline)
    release = capture.json('release', 'https://api.github.com/repos/konoui/m-league-game-db/releases/latest')
    asset = next(a for a in release['assets'] if a['name'] == 'metadata.zip')
    archive = directory / 'history' / 'metadata.zip'
    if not args.offline:
        with urlopen(asset['browser_download_url'], timeout=40) as response:
            archive.write_bytes(response.read())
            status = response.status
    else:
        status = None
    checks = []
    with zipfile.ZipFile(archive) as zipped:
        members = {n.split('/')[-1].split('#')[0]: n for n in zipped.namelist() if n.startswith('metadata/') and '#' in n}
        for match in sample['matches']:
            if match['id'] not in members:
                continue
            historical = json.loads(zipped.read(members[match['id']]))
            expected = {(p['name'], p['team_id']) for p in match['players']}
            teams = {normalized(t['name']): t['id'] for t in sample['teams']}
            actual = {(normalized(p['name']), teams.get(normalized(p['team']))) for p in historical['players']}
            checks.append({'match_id': match['id'], 'date_equal': historical['date'] == match['date'],
                           'round_equal': historical['matchNumber'] == match['round'], 'lineup_equal': expected == actual})
        mapping = json.loads(zipped.read(f'game_date_mapping/{args.date.year}.json'))
    report = {'release': release['tag_name'], 'published_at': release['published_at'],
              'asset_url': asset['browser_download_url'], 'asset_size': archive.stat().st_size,
              'sha256': hashlib.sha256(archive.read_bytes()).hexdigest(), 'http_status': status,
              'year_mapping_last_date': max(mapping), 'matched_games': len(checks), 'checks': checks}
    dump(directory / 'history-report.json', report)
    print(json.dumps({k: v for k, v in report.items() if k != 'checks'}, ensure_ascii=False, indent=2))
    return 0 if checks and all(c['date_equal'] and c['round_equal'] and c['lineup_equal'] for c in checks) else 1


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--date', type=date.fromisoformat, required=True)
    parser.add_argument('--offline', action='store_true')
    raise SystemExit(run(parser.parse_args()))
