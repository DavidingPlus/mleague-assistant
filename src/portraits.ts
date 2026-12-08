import portraits from './portraits.json' with { type: 'json' }

export function portraitForPlayer(id: string | null): string | null {
  const file = id && Object.hasOwn(portraits, id) ? portraits[id as keyof typeof portraits] : null
  return file ? `players/${file}.png` : null
}
