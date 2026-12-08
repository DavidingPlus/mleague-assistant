import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { formatTime, parseViewing, resourcesForTable } from '../src/data.ts'

const snapshot = () => JSON.parse(readFileSync(new URL('../public/viewing.json', import.meta.url), 'utf8'))

test('real snapshot supports pending lineups and table-level recording parts without inventing matches', () => {
  const data = parseViewing(snapshot())
  assert.equal(data.matches.length, 36)
  assert.equal(data.resources.length, 12)
  assert.equal(data.matches.filter(m => m.players.every(p => p.id && p.name)).length, 16)
  assert.equal(data.matches.filter(m => m.date === data.reference_date).length, 4)
  assert.equal(resourcesForTable(data, '2026-12-07', 'A').length, 2)
  assert.equal(resourcesForTable(data, '2026-12-07', 'B').length, 0)
  assert.equal(resourcesForTable(data, '2026-12-02', 'A').length, 0)
  assert.equal(data.resources.filter(r => r.granularity === 'match').length, 0)
  assert.equal(data.validation.status, 'partial')
  assert.equal(formatTime('2026-12-08T02:35:08.110Z'), '12/08 10:35')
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
    d => { d.collection.status = 'failed' },
    d => { d.matches[0].date = '2026-02-30' },
    d => { d.matches[0].players.pop() },
    d => { d.matches[1].id = d.matches[0].id },
    d => { d.resources[0].url = 'javascript:alert(1)' },
    d => { d.resources[0].url = 'https://v.douyu.com.evil.test/show/example' },
    d => { d.resources[0].status = 'candidate_only' },
    d => { d.resources[0].page_status = 'identity_unconfirmed' },
    d => { d.resources[0].match_ids = ['not-a-match'] },
    d => { d.resources[0].match_ids = [d.matches[0].id, d.matches[2].id] },
    d => { d.resources[0].granularity = 'match' },
  ]
  for (const mutate of cases) {
    const data = snapshot()
    mutate(data)
    assert.throws(() => parseViewing(data))
  }
})
