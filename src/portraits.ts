import portraits from './portraits.json' with { type: 'json' }

export function canonicalPlayerId(id: string | null): string | null {
  return id && Object.hasOwn(portraits, id) ? portraits[id as keyof typeof portraits] : null
}

export function portraitForPlayer(id: string | null): string | null {
  const file = canonicalPlayerId(id)
  return file ? `players/${file}.png` : null
}
