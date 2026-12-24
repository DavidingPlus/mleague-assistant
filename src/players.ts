import { canonicalPlayerId } from './portraits.ts'
import { orderReplays } from './data.ts'
import type { Match, Player, Resource, ViewingData } from './data.ts'

export function playerKey(player: Player): string | null {
  if (!player.id || !player.name) return null
  const identity = canonicalPlayerId(player.id) ?? player.name.normalize('NFKC').replace(/\s+/g, '').toLowerCase()
  return `${player.team_id}/${identity}`
}

export function teamRosters(data: ViewingData): Map<string, Player[]> {
  const teams = new Map<string, Map<string, Player>>()
  for (const match of data.matches) {
    for (const player of match.players) {
      const key = playerKey(player)
      if (!key) continue
      if (!teams.has(player.slug)) teams.set(player.slug, new Map())
      teams.get(player.slug)!.set(key, { ...player, id: canonicalPlayerId(player.id) ?? player.id })
    }
  }
  return new Map([...teams].map(([slug, players]) => [slug, [...players.values()].sort((a, b) => a.id!.localeCompare(b.id!))]))
}

export type PlayerMatch = { match: Match; replays: Resource[] }

export function matchesForPlayer(data: ViewingData, player: Player): PlayerMatch[] {
  const key = playerKey(player)
  if (!key) return []
  const replays = new Map<string, Resource[]>()
  for (const resource of data.resources) {
    if (resource.kind !== 'replay') continue
    for (const id of resource.match_ids) {
      if (!replays.has(id)) replays.set(id, [])
      replays.get(id)!.push(resource)
    }
  }
  for (const [id, parts] of replays) {
    const authors = [...new Set(parts.map(r => r.author))]
    replays.set(id, authors.flatMap(author => orderReplays(parts.filter(r => r.author === author))))
  }
  return data.matches.filter(match => match.players.some(p => playerKey(p) === key))
    .sort((a, b) => b.date.localeCompare(a.date) || a.table.localeCompare(b.table) || a.round - b.round)
    .map(match => ({ match, replays: replays.get(match.id) ?? [] }))
}
