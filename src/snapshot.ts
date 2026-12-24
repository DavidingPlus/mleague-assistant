import { parseViewing } from './data.ts'
import type { ViewingData } from './data.ts'

export const MAX_BYTES = 5 * 1024 * 1024

export async function fetchSnapshot(baseUrl: string, fetcher: typeof fetch = fetch, dataUrl?: string): Promise<ViewingData> {
  const response = await fetcher(dataUrl || `${baseUrl}api/viewing`, { cache: 'no-store', signal: AbortSignal.timeout(10_000) })
  if (response.status === 503) throw new Error('暂无观赛数据，首次采集可能尚未完成，请稍后重试。')
  if (!response.ok) throw new Error(`数据请求失败（HTTP ${response.status}）。`)
  if (Number(response.headers.get('content-length')) > MAX_BYTES) throw new Error('观赛数据文件过大。')
  const text = await response.text()
  if (new TextEncoder().encode(text).byteLength > MAX_BYTES) throw new Error('观赛数据文件过大。')
  return parseViewing(JSON.parse(text))
}
