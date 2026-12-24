import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { commentatorEntries, defaultMatchDate, formatTime, parseViewing, resourcesForTable } from '../src/data.ts'
import { portraitForPlayer } from '../src/portraits.ts'

const snapshot = () => JSON.parse(readFileSync(new URL('../scripts/samples/viewing-2026-12-08-season.json', import.meta.url), 'utf8'))

test('the automatically published website snapshot remains valid on match days and days off', () => {
  const current = parseViewing(snapshot())
  assert.ok(current.matches.length > 0)
  assert.ok(defaultMatchDate(current))
})

test('a refreshed snapshot defaults to the latest match day when its reference date is a day off', () => {
  const data = parseViewing(snapshot())
  assert.equal(defaultMatchDate({ ...data, reference_date: '2026-12-09' }), '2026-12-08')
  assert.equal(defaultMatchDate({ ...data, reference_date: '2026-09-01' }), '2026-09-14')
})

test('real snapshot supports pending lineups and table-level recording parts without inventing matches', () => {
  const data = parseViewing(snapshot())
  assert.equal(data.matches.length, 300)
  assert.equal(data.season?.year, 2026)
  assert.equal(data.matches[0]!.date, '2026-09-14')
  assert.ok(resourcesForTable(data, '2026-09-14', 'A').length > 0)
  assert.ok(data.resources.length > 0)
  assert.ok(data.matches.some(m => m.players.every(p => p.id && p.name)))
  assert.equal(data.matches.filter(m => m.date === data.reference_date).length, 4)
  assert.ok(resourcesForTable(data, '2026-12-01', 'A').length > 0)
  assert.equal(resourcesForTable(data, '2026-12-02', 'A').length, 0)
  assert.equal(data.resources.filter(r => r.granularity === 'match').length, 0)
  assert.ok(data.resources.every(r => ['立直解说卡卡', '优衣先辈', 'Alisa丶sama'].includes(r.author!)))
  assert.ok(data.resources.some(r => r.author === '立直解说卡卡'))
  assert.equal(formatTime('2026-12-08T02:35:08.110Z'), '12/08 10:35')
})

test('all 40 player portraits are high resolution and every published player ID maps to a local asset', () => {
  const sources = JSON.parse(readFileSync(new URL('../public/players/sources.json', import.meta.url), 'utf8'))
  assert.equal(sources.players.length, 40)
  for (const player of sources.players) {
    const file = portraitForPlayer(player.id)
    assert.ok(file)
    const png = readFileSync(new URL(`../public/${file}`, import.meta.url))
    assert.ok(png.readUInt32BE(16) >= 640)
    assert.ok(png.readUInt32BE(20) >= 960)
  }
  for (const player of parseViewing(snapshot()).matches.flatMap(m => m.players).filter(p => p.id)) {
    assert.ok(portraitForPlayer(player.id), player.id!)
  }
  assert.equal(portraitForPlayer(null), null)
  assert.equal(portraitForPlayer('../evil'), null)
})

test('snapshots without collection timestamps keep replays and use independent live status', () => {
  const input = snapshot()
  delete input.captured_at
  delete input.source_fetched_at
  const data = parseViewing(input)
  assert.ok(!('captured_at' in data))
  assert.ok(!('source_fetched_at' in data))
  assert.ok(data.resources.some(r => r.kind === 'live'))
  const resources = resourcesForTable(data, data.reference_date, 'A', Date.parse('2026-12-08T12:42:00Z'))
  assert.ok(resourcesForTable(data, '2026-12-01', 'A').some(r => r.kind === 'replay'))
  assert.ok(resources.every(r => r.kind === 'replay'))
})

test('each named commentator has live, replay or disabled entries; stale live URLs never persist', () => {
  const data = parseViewing(snapshot())
  const now = Date.parse(data.captured_at!) + 60_000
  const entries = commentatorEntries(data, data.reference_date, 'A', now)
  assert.equal(entries.length, 3)
  assert.ok(entries.some(e => e.resources.some(r => r.kind === 'live')))
  for (const entry of entries.filter(e => e.resources.some(r => r.kind === 'live'))) {
    assert.ok(entry.resources.every(r => r.kind === 'live'))
  }
  assert.ok(resourcesForTable(data, data.reference_date, 'A', now + 16 * 60_000).every(r => r.kind === 'replay'))
  assert.ok(resourcesForTable(data, data.reference_date, 'A', now + 24 * 60 * 60_000).every(r => r.kind === 'replay'))
  assert.ok(commentatorEntries(data, '2026-12-15', 'A', now).every(e => !e.resources.length))
  const replay = data.resources.find(resource => resource.kind === 'replay')!
  const match = data.matches.find(match => replay.match_ids.includes(match.id))!
  const replayNow = Date.parse(`${match.date}T12:00:00+09:00`)
  const withLive = { ...data, captured_at: new Date(replayNow).toISOString(), resources: [replay,
    { ...replay, id: '202437', kind: 'live' as const, url: 'https://www.douyu.com/202437' }] }
  assert.equal(commentatorEntries(withLive, match.date, match.table, replayNow)
    .find(entry => entry.name === replay.author)!.resources[0]!.kind, 'live')
  assert.deepEqual(commentatorEntries(withLive, match.date, match.table, replayNow, 'replay')
    .find(entry => entry.name === replay.author)!.resources, [replay])
  const old = snapshot()
  old.resources[0].author = '立直猫头鹰'
  assert.ok(parseViewing(old).resources.every(r => r.author !== '立直猫头鹰'))
})

test('only selected public fields survive import and players are ordered by team ID', () => {
  const input = snapshot()
  input.matches[0].players.reverse()
  input.matches[0].players[0].rank = 1
  input.matches[0].players[0].point = 'SECRET_SCORE'
  input.matches[0].complete = true
  input.resources[0].title = 'SECRET_RESULT'
  const data = parseViewing(input)
  const encoded = JSON.stringify(data)
  for (const forbidden of ['SECRET_SCORE', 'SECRET_RESULT', '"rank"', '"point"', '"title"', '"complete"']) {
    assert.ok(!encoded.includes(forbidden), forbidden)
  }
  assert.deepEqual(data.matches[0].players.map(p => p.team_id), [...data.matches[0].players.map(p => p.team_id)].sort())
})

test('invalid imports, unsafe links, unverified candidates and wrong match associations are rejected', () => {
  const cases: ((data: ReturnType<typeof snapshot>) => void)[] = [
    d => { d.schema = 'unknown' },
    d => { d.season = { year: '2026', name: 'invalid' } },
    d => { d.collection.status = 'failed' },
    d => { d.matches[0].date = '2026-02-30' },
    d => { d.matches[0].players.pop() },
    d => { d.matches[1].id = d.matches[0].id },
    d => { d.resources[0].url = 'javascript:alert(1)' },
    d => { d.resources[0].url = 'https://v.douyu.com.evil.test/show/example' },
    d => { d.resources[0].status = 'candidate_only' },
    d => { d.resources[0].page_status = 'identity_unconfirmed' },
    d => { d.resources[0].match_ids = ['not-a-match'] },
    d => { d.resources[0].match_ids = [d.matches[0].id, d.matches.at(-1).id] },
    d => { d.resources[0].granularity = 'match' },
  ]
  for (const mutate of cases) {
    const data = snapshot()
    mutate(data)
    assert.throws(() => parseViewing(data))
  }
})

test('replays use verified start times and keep separate broadcasts together in both views', async () => {
  const { matchesForPlayer } = await import('../src/players.ts')
  const input = snapshot()
  const match = input.matches.find((m: any) => m.players[0].name)
  const base = input.resources.find((r: any) => r.kind === 'replay')
  function part(id: string, show_id: string, start_time?: number) {
    return { ...base, match_ids: [match.id], id, show_id, start_time, author: '优衣先辈',
      status: 'table_metadata', granularity: 'recording_part', url: 'https://v.douyu.com/show/' + id }
  }
  input.resources = [part('a', '99', 1793000500), part('b', '10', 1793000300), part('z', '99', 1793000100)]
  const data = parseViewing(input)
  const expected = ['z', 'a', 'b']
  assert.deepEqual(commentatorEntries(data, match.date, match.table)[1]!.resources.map(r => r.id), expected)
  const row = matchesForPlayer(data, match.players[0]).find(row => row.match.id === match.id)!
  assert.deepEqual(row.replays.map(r => r.id), expected)
  assert.ok(!row.replays.some(r => r.uncertainOrder))
  input.resources = [part('c', '99'), part('z', '99', 1793000100), part('a', '99', 1793000100)]
  const uncertain = commentatorEntries(parseViewing(input), match.date, match.table)[1]!.resources
  assert.deepEqual(uncertain.map(r => r.id), ['a', 'z', 'c'])
  assert.ok(uncertain.every(r => r.uncertainOrder))
  for (const invalid of [{ start_time: '1' }, { start_time: 1793000500000 }, { duration: -1 },
    { show_id: '../' }, { upload_date: '2026-02-30' }, { match_ids: [input.matches.at(-1).id] }]) {
    const copy = structuredClone(input)
    Object.assign(copy.resources[0], invalid)
    assert.throws(() => parseViewing(copy))
  }
})
