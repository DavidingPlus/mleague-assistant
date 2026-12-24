"""Export a private, spoiler-free, per-show audit for completed games only."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import time

if __package__:
    from .collect_server import COOLDOWN, DATA, read_json
else:
    from collect_server import COOLDOWN, DATA, read_json

FIELDS = ('date', 'table', 'author', 'show_id', 'expected', 'found', 'verified', 'confirmed',
          'retained', 'pending', 'missing_start', 'unavailable', 'status', 'reason', 'review')


def coverage(snapshot, state, blocked=False):
    if (not snapshot.get('captured_at') or snapshot['captured_at'] != state.get('snapshot_at')
            or snapshot['season']['year'] != state.get('year') or snapshot['collection']['status'] != 'success'):
        raise ValueError('Read a matching published snapshot and replay state')
    games = {m['id']: m for m in snapshot['matches']}
    days = defaultdict(set)
    for mid in state['completed_match_ids']:
        game = games[mid]
        days[game['date']].add(game['table'])
    public = {r['id']: r for r in snapshot['resources'] if r['kind'] == 'replay'}
    videos = defaultdict(list)
    for part in state['videos'].values():
        if part.get('show_id'):
            videos[(part['author'], part['show_id'])].append(part)

    rows = []
    assigned = set()
    for session in state['sessions'].values():
        day, author, sid = session.get('day'), session['author'], session['show_id']
        if day not in days:
            continue
        assessment = session['assessment']
        reason, tables = assessment['reason'], assessment['tables']
        mixed = assessment.get('mixed')
        excluded = assessment['confidence'] == 'non_target' and not mixed
        event = reason == 'event_metadata'
        table = '-' if excluded else '*' if event else tables[0] if not mixed and len(tables) == 1 else '?'
        if table in ('A', 'B') and table not in days[day]:
            continue
        parts = videos[author, sid]
        assigned.update(p['id'] for p in parts)
        expected = session.get('expected')
        verified = {p['id'] for p in parts if p.get('verified') and not p.get('conflict')}
        posted = {p['id'] for p in parts if p['id'] in public}
        confirmed = len(posted & verified) if assessment['confidence'] == 'confirmed' else 0
        unavailable = sum(p.get('last_check') == 'unavailable' for p in parts)
        missing = sum(not p.get('start_time') for p in parts)
        issues = {p.get('conflict') or p.get('last_check', 'not_checked') for p in parts}
        issues.discard('metadata_consistent')
        if excluded:
            status = 'excluded'
        elif unavailable:
            status = 'unavailable'
        elif expected == 0 and not parts:
            status = 'not_public'
        elif expected is None or len(parts) > expected:
            status = 'unknown_count'
        elif len(parts) < expected:
            status = 'partial'
        elif len(verified) < len(parts):
            status = 'unverified'
        elif confirmed < len(parts):
            status = 'needs_review'
        else:
            status = 'missing_time' if missing else 'complete'
        if mixed:
            issues.add('possible_mixed_program')
        if blocked and status in ('partial', 'unverified', 'unknown_count', 'not_public'):
            issues.add(status)
            status = 'blocked'
        rows.append(dict(date=day, table=table, author=author, show_id=sid, expected=expected,
                         found=len(parts), verified=len(verified), confirmed=confirmed,
                         retained=len(posted) - confirmed,
                         pending=0 if excluded else sum(p['id'] not in posted and p.get('last_check') != 'unavailable'
                                                        for p in parts),
                         missing_start=missing, unavailable=unavailable, status=status,
                         reason='|'.join([reason, *sorted(issues)]), review=assessment.get('review')))
    for vid in public.keys() - assigned:
        r = public[vid]
        game = games[r['match_ids'][0]]
        if game['date'] not in days or not set(r['match_ids']).intersection(state['completed_match_ids']):
            continue
        rows.append(dict(date=game['date'], table='*' if r['status'] == 'event_metadata' else game['table'],
                         author=r['author'], show_id=r.get('show_id'), confirmed=0, retained=1,
                         missing_start=int(not r.get('start_time')), status='legacy', reason=vid))
    occupied = {(r['date'], r['table'], r['author']) for r in rows}
    for day, tables in days.items():
        for table in tables:
            for author in state['rooms']:
                if (day, table, author) in occupied:
                    continue
                scan = state.get('archive_progress', {}).get(author, {})
                reason = scan.get('stop', 'not_scanned')
                if (day, '*', author) in occupied:
                    reason = 'event_scope'
                elif (day, '?', author) in occupied:
                    reason = 'unresolved_table'
                rows.append(dict(date=day, table=table, author=author,
                                 status='blocked' if blocked else 'not_found', reason=reason))
    return sorted(rows, key=lambda r: (r['date'], r['table'], r['author'], r.get('show_id') or '', r['reason']))


def totals(rows):
    counts = defaultdict(Counter)
    for row in rows:
        record = counts[row['author']]
        if row['status'] in ('not_found', 'excluded'):
            record[row['status']] += 1
            continue
        record['shows'] += int(bool(row.get('show_id')))
        for key in FIELDS[4:12]:
            record[key] += row.get(key) or 0
        if row.get('expected') is not None:
            record['shortfall'] += max(0, row['expected'] - row['found'])
    return counts


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', type=Path, default=DATA)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    marker = args.data_dir / '.douyu-blocked'
    rows = coverage(read_json(args.data_dir / 'viewing.json'), read_json(args.data_dir / 'replay-state.json'),
                    marker.exists() and time.time() - marker.stat().st_mtime < COOLDOWN)
    with args.output.open('w', encoding='utf-8', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS, lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps(totals(rows), ensure_ascii=False, indent=2))
