export type LiveState = 'checking' | 'live' | 'offline' | 'loop' | 'unknown'
export type RoomStatus = { roomId: string; state: LiveState; checkedAt: string | null }

export const liveStateLabels: Record<LiveState, string> = {
  checking: '查询中…', live: '正在直播', offline: '未开播', loop: '视频轮播', unknown: '状态未知',
}

export function parseRoomStatus(value: unknown, roomId: string): 'live' | 'offline' | 'loop' {
  const room = (value as { room?: Record<string, unknown> } | null)?.room
  if (!room || String(room.room_id) !== roomId) throw new Error('直播间身份不匹配。')
  if (room.show_status === 2) return 'offline'
  if (room.show_status === 1 && room.videoLoop === 0) return 'live'
  if (room.show_status === 1 && room.videoLoop === 1) return 'loop'
  throw new Error('直播间状态字段无效。')
}

export async function fetchRoomStatus(roomId: string, baseUrl: string, fetcher: typeof fetch = fetch): Promise<RoomStatus> {
  try {
    const response = await fetcher(`${baseUrl}api/live-status/${roomId}`, {
      cache: 'no-store', signal: AbortSignal.timeout(12_000),
    })
    if (!response.ok) throw new Error('无法查询直播间。')
    const result = await response.json() as RoomStatus
    if (result.roomId !== roomId || !['live', 'offline', 'loop'].includes(result.state) ||
      typeof result.checkedAt !== 'string' || !Number.isFinite(Date.parse(result.checkedAt))) {
      throw new Error('直播间响应无效。')
    }
    return { roomId, state: result.state, checkedAt: result.checkedAt }
  } catch {
    // Failed requests must never be mistaken for a confirmed offline room.
    return { roomId, state: 'unknown', checkedAt: null }
  }
}
