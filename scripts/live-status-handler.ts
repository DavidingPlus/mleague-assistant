import commentators from '../src/commentators.json' with { type: 'json' }
import { parseRoomStatus } from '../src/live.ts'

// Use only Web APIs so Vite and EdgeOne return the same public response.
export async function handleLiveStatusRequest(roomId: string, method: string, fetcher: typeof fetch = fetch): Promise<Response> {
  const headers: Record<string, string> = {
    'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store',
  }
  if (method !== 'GET') {
    return new Response(JSON.stringify({ error: '仅支持 GET 查询。' }), { status: 405, headers: { ...headers, Allow: 'GET' } })
  }
  if (!commentators.some(room => room.room_id === roomId)) {
    return new Response(JSON.stringify({ error: '未知直播间。' }), { status: 404, headers })
  }
  const controller = new AbortController()
  const timeout = setTimeout(() => controller.abort(), 10_000)
  try {
    const upstream = await fetcher(`https://www.douyu.com/betard/${roomId}`, {
      cache: 'no-store', signal: controller.signal, redirect: 'error',
    })
    if (!upstream.ok) throw new Error('斗鱼请求失败。')
    const state = parseRoomStatus(await upstream.json(), roomId)
    return new Response(JSON.stringify({ roomId, state, checkedAt: new Date().toISOString() }), { headers })
  } catch {
    return new Response(JSON.stringify({ error: '暂时无法查询直播间状态。' }), { status: 502, headers })
  } finally {
    clearTimeout(timeout)
  }
}
