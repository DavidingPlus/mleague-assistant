import { parseViewing } from './data.ts'
import type { ViewingData } from './data.ts'

export const GITHUB_DATA_URL = 'https://raw.githubusercontent.com/DavidingPlus/mleague-assistant/master/public/viewing.json'
export const SYNC_INTERVAL_MS = 5 * 60 * 1000
export const CACHE_KEY = 'mleague-assistant:viewing-v1'
const MAX_BYTES = 5 * 1024 * 1024
export type Snapshot = { raw: unknown; data: ViewingData }

export function parseSnapshot(raw: unknown): Snapshot {
  return { raw, data: parseViewing(raw) }
}

export async function fetchSnapshot(url: string, fetcher: typeof fetch = fetch): Promise<Snapshot> {
  const response = await fetcher(url, { cache: 'no-store', signal: AbortSignal.timeout(10_000) })
  if (!response.ok) throw new Error(`数据请求失败（HTTP ${response.status}）。`)
  if (Number(response.headers.get('content-length')) > MAX_BYTES) throw new Error('观赛数据文件过大。')
  const text = await response.text()
  if (new TextEncoder().encode(text).byteLength > MAX_BYTES) throw new Error('观赛数据文件过大。')
  return parseSnapshot(JSON.parse(text))
}

export function readCachedSnapshot(storage: Pick<Storage, 'getItem'>): Snapshot | null {
  try {
    const text = storage.getItem(CACHE_KEY)
    if (!text || new TextEncoder().encode(text).byteLength > MAX_BYTES) return null
    return parseSnapshot(JSON.parse(text))
  } catch { return null }
}

export function cacheSnapshot(snapshot: Snapshot, storage: Pick<Storage, 'setItem'>): boolean {
  try {
    storage.setItem(CACHE_KEY, JSON.stringify(snapshot.raw))
    return true
  } catch { return false }
}

export function isNewerOrEqual(incoming: ViewingData, current: ViewingData | null): boolean {
  return !current || Date.parse(incoming.captured_at) >= Date.parse(current.captured_at)
}
