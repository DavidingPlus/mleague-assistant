import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { parseViewing } from '../src/data.ts'
import { canonicalPlayerId, portraitForPlayer } from '../src/portraits.ts'
import { matchesForPlayer, playerKey, teamRosters } from '../src/players.ts'
import type { Player, ViewingData } from '../src/data.ts'

const data = () => parseViewing(JSON.parse(readFileSync(new URL('../scripts/samples/viewing-2026-12-08-season.json', import.meta.url), 'utf8')))

test('all ten season rosters contain four unique players, merging official ID aliases', () => {
  const rosters = teamRosters(data())
  assert.equal(rosters.size, 10)
  for (const [slug, players] of rosters) {
    assert.equal(players.length, 4, slug)
    assert.equal(new Set(players.map(playerKey)).size, 4)
    assert.ok(players.every(p => canonicalPlayerId(p.id) === p.id))
  }
})

test('December 24 lineup aliases retain the same roster entry, portrait and match history', () => {
  const source = data()
  for (const [id, aliasId, name] of [
    ['P0000086', 'ishii_kazuma', '石井一馬'],
    ['P0000006', 'katumata_kenji', '勝又健志'],
  ] as const) {
    const match = source.matches.find(m => m.players.some(p => p.id === id))!
    const player = match.players.find(p => p.id === id)!
    const alias = { ...player, id: aliasId, name }
    const lineup = { ...match, id: 'lineup', date: '2026-12-24', players: match.players.map(p => p.id === id ? alias : p) }
    const fixture = { ...source, matches: [match, lineup], resources: [] }

    assert.deepEqual(teamRosters(fixture).get(player.slug)!.map(p => p.id), [id])
    assert.equal(portraitForPlayer(alias.id), `players/${id}.png`)
    assert.deepEqual(matchesForPlayer(fixture, player).map(row => row.match.id), [lineup.id, match.id])
  }
})

test('player search includes only their announced appearances and keeps calendar data unchanged', () => {
  const source = data()
  const before = JSON.stringify(source)
  const player = teamRosters(source).get('drivens')![0]!
  const rows = matchesForPlayer(source, player)
  assert.ok(rows.length > 0)
  assert.ok(rows.every(row => row.match.players.some(p => playerKey(p) === playerKey(player))))
  assert.ok(rows.length < source.matches.filter(m => m.players.some(p => p.team_id === player.team_id)).length)
  assert.ok(rows.every((row, i) => i === 0 || rows[i - 1]!.match.date >= row.match.date))
  assert.equal(JSON.stringify(source), before)
  assert.deepEqual(matchesForPlayer(source, { ...player, id: null, name: null }), [])
})

test('aliases match across dates and replay links are attached to the exact round, never a live room', () => {
  const source = data()
  const match = source.matches.find(m => m.players.some(p => p.id === 'P0000010'))!
  const player = match.players.find(p => p.id === 'P0000010')!
  const alias: Player = { ...player, id: 'oi_takaharu', name: '多井隆晴' }
  assert.equal(playerKey(alias), playerKey(player))
  const first = { ...match, id: 'first', round: 1 }
  const second = { ...match, id: 'second', round: 2, players: match.players.map(p => p.id === player.id ? alias : p) }
  const fixture: ViewingData = { ...source, matches: [first, second], resources: [
    { id: 'one', kind: 'replay', url: 'https://v.douyu.com/show/one', author: '优衣先辈', granularity: 'match', match_ids: ['second'] },
    { id: 'both', kind: 'replay', url: 'https://v.douyu.com/show/both', author: '立直解说卡卡', granularity: 'recording_part', match_ids: ['first', 'second'] },
    { id: '202437', kind: 'live', url: 'https://www.douyu.com/202437', author: '立直解说卡卡', granularity: 'table_session', match_ids: ['first', 'second'] },
  ] }
  const rows = matchesForPlayer(fixture, player)
  assert.deepEqual(rows.map(r => [r.match.id, r.replays.map(v => v.id)]), [['first', ['both']], ['second', ['one', 'both']]])
  assert.equal(teamRosters(fixture).get(player.slug)!.filter(p => playerKey(p) === playerKey(player)).length, 1)
  const noReplay = matchesForPlayer({ ...fixture, resources: [] }, player)
  assert.equal(noReplay.length, 2)
  assert.ok(noReplay.every(row => row.replays.length === 0))
})
