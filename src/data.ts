import commentators from './commentators.json' with { type: 'json' }

export type Table = 'A' | 'B'
export type Player = { team_id: string; team: string; slug: string; id: string | null; name: string | null }
export type Match = { id: string; date: string; table: Table; round: number; players: Player[] }
export type Resource = {
  id: string
  kind: 'live' | 'replay'
  url: string
  author: string | null
  granularity: 'match' | 'table_session' | 'recording_part' | 'event_session'
  match_ids: string[]
  show_id?: string
  session_start?: number
  start_time?: number
  duration?: number
  upload_date?: string
  uncertainOrder?: boolean
}
export type ViewingData = {
  schema: string
  season: { year: number; name: string } | null
  reference_date: string
  captured_at?: string
  collection: { status: string; warning_count: number }
  validation: { status: string; playback_verified: boolean }
  matches: Match[]
  resources: Resource[]
}

function object(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('JSON 数据结构无效。')
  return value as Record<string, unknown>
}

function text(value: unknown): string {
  if (typeof value !== 'string' || !value.trim()) throw new Error('JSON 缺少必要的文本字段。')
  return value
}

function optionalText(value: unknown): string | null {
  return value == null ? null : text(value)
}

function array(value: unknown): unknown[] {
  if (!Array.isArray(value)) throw new Error('JSON 缺少比赛或观赛入口列表。')
  return value
}

function day(value: unknown): string {
  const result = text(value)
  if (!/^\d{4}-\d{2}-\d{2}$/.test(result) ||
      !Number.isFinite(Date.parse(result)) || new Date(result).toISOString().slice(0, 10) !== result) {
    throw new Error('比赛日期格式无效。')
  }
  return result
}

function timestamp(value: unknown): string {
  const result = text(value)
  if (!Number.isFinite(Date.parse(result))) throw new Error('JSON 的更新时间无效。')
  return result
}

function replayMetadata(resource: Record<string, unknown>): Partial<Resource> {
  const result: Partial<Resource> = {}
  if (resource.show_id != null) {
    const id = text(resource.show_id)
    if (!/^[1-9]\d{0,18}$/.test(id)) throw new Error('回放直播场次 ID 无效。')
    result.show_id = id
  }
  for (const field of ['session_start', 'start_time'] as const) {
    const seconds = resource[field]
    if (seconds == null) continue
    if (typeof seconds !== 'number' || !Number.isInteger(seconds) || seconds < 1e9 || seconds >= 1e10) {
      throw new Error('回放时间应为 Unix 秒。')
    }
    result[field] = seconds
  }
  if (resource.duration != null) {
    const seconds = resource.duration
    if (typeof seconds !== 'number' || !Number.isFinite(seconds) || seconds < 0) throw new Error('回放时长无效。')
    result.duration = seconds
  }
  if (resource.upload_date != null) result.upload_date = day(resource.upload_date)
  return result
}

// Sort each commentator's recordings as whole shows, keeping caller-owned arrays unchanged.
export function orderReplays(resources: Resource[]): Resource[] {
  const groups = new Map<string, Resource[]>()
  for (const r of resources) {
    const key = JSON.stringify([r.author, r.show_id ?? r.id])
    if (!groups.has(key)) groups.set(key, [])
    groups.get(key)!.push(r)
  }
  const first = (group: Resource[]) => Math.min(...group.map(r => r.session_start ?? r.start_time ?? Infinity))
  const compare = (a: Resource, b: Resource) => ((a.start_time ?? Infinity) - (b.start_time ?? Infinity)) ||
    (a.id < b.id ? -1 : a.id > b.id ? 1 : 0)
  const starts = resources.map(r => r.start_time)
  const uncertain = resources.length > 1 && (starts.includes(undefined) || new Set(starts).size !== starts.length)
  const sorted = [...groups.values()].sort((a, b) => first(a) - first(b)).flatMap(group => group.sort(compare))
  return uncertain ? sorted.map(r => ({ ...r, uncertainOrder: true })) : sorted
}

// Project imported data onto public fields; never render raw titles or result fields.
export function parseViewing(value: unknown): ViewingData {
  const input = object(value)
  if (input.schema !== 'douyu-link-probe-1') throw new Error('不支持这份 JSON 的数据版本。')
  const collection = object(input.collection)
  const validation = object(input.validation)
  if (collection.status !== 'success') throw new Error('这份数据采集失败，请导入成功采集的 viewing.json。')
  if (!Number.isInteger(collection.warning_count) || Number(collection.warning_count) < 0) {
    throw new Error('JSON 的告警数量无效。')
  }
  if (!['partial', 'passed', 'blocked'].includes(text(validation.status))) throw new Error('JSON 的验证状态无效。')
  const matches = array(input.matches).map((raw): Match => {
    const match = object(raw)
    if (!['A', 'B'].includes(text(match.table)) || ![1, 2].includes(Number(match.round))) {
      throw new Error('比赛桌号或场次无效。')
    }
    const players = array(match.players).map((raw): Player => {
      const player = object(raw)
      return { team_id: text(player.team_id), team: text(player.team), slug: text(player.slug),
        id: optionalText(player.id), name: optionalText(player.name) }
    }).sort((a, b) => a.team_id.localeCompare(b.team_id))
    if (players.length !== 4 || new Set(players.map(p => p.team_id)).size !== 4) {
      throw new Error('每场比赛应包含四支不同战队。')
    }
    return { id: text(match.id), date: day(match.date), table: match.table as Table, round: Number(match.round), players }
  }).sort((a, b) => a.date.localeCompare(b.date) || a.table.localeCompare(b.table) || a.round - b.round)
  const byId = new Map(matches.map(match => [match.id, match]))
  if (byId.size !== matches.length || !matches.length) throw new Error('比赛记录为空或存在重复 ID。')
  const resources = array(input.resources).map((raw): Resource => {
    const resource = object(raw)
    const kind = resource.kind
    if (!['match_metadata', 'table_metadata', 'event_metadata'].includes(text(resource.status)) ||
        (kind === 'replay' ? resource.page_status !== 'metadata_consistent' :
          kind !== 'live' || resource.page_status !== 'room_metadata_received' || resource.is_live !== true)) {
      throw new Error('存在未经元数据核对的观赛入口。')
    }
    const id = text(resource.id)
    const url = new URL(text(resource.url))
    const expected = kind === 'live' ? `https://www.douyu.com/${id}` : `https://v.douyu.com/show/${id}`
    if (!/^[a-zA-Z0-9]+$/.test(id) || (kind === 'live' && !/^\d+$/.test(id)) || url.href !== expected) {
      throw new Error('观赛入口必须是有效的斗鱼观看链接。')
    }
    const matchIds = array(resource.match_ids).map(text)
    const linked = matchIds.map(id => byId.get(id))
    const eventScope = resource.granularity === 'event_session' && resource.status === 'event_metadata'
    if (!linked.length || new Set(matchIds).size !== matchIds.length || linked.some(match => !match) ||
        new Set(linked.map(match => eventScope ? match!.date : `${match!.date}/${match!.table}`)).size !== 1) {
      throw new Error('观赛入口与比赛日期或桌号不一致。')
    }
    const granularity = resource.granularity
    if (!['match', 'table_session', 'recording_part', 'event_session'].includes(text(granularity)) ||
        ((granularity === 'event_session') !== (resource.status === 'event_metadata')) ||
        (granularity === 'match' && (matchIds.length !== 1 || resource.status !== 'match_metadata'))) {
      throw new Error('观赛入口的场次粒度无效。')
    }
    return { id, kind: kind as Resource['kind'], url: url.href, author: optionalText(resource.author),
      granularity: granularity as Resource['granularity'], match_ids: matchIds,
      ...(kind === 'replay' ? replayMetadata(resource) : {}) }
  })
  if (new Set(resources.map(r => `${r.kind}/${r.id}`)).size !== resources.length) throw new Error('观赛入口 ID 重复。')
  const sessions = new Map<string, string>()
  for (const r of resources) {
    if (!r.show_id) continue
    const key = JSON.stringify([r.author, r.show_id])
    const scope = JSON.stringify([r.granularity, [...r.match_ids].sort()])
    if (sessions.has(key) && sessions.get(key) !== scope) throw new Error('同一直播场次的赛事归属冲突。')
    sessions.set(key, scope)
  }
  return {
    schema: text(input.schema), reference_date: day(input.reference_date),
    season: input.season == null ? null : (() => {
      const season = object(input.season)
      if (!Number.isInteger(season.year) || Number(season.year) < 2018) throw new Error('赛季信息无效。')
      return { year: Number(season.year), name: text(season.name) }
    })(),
    ...(input.captured_at == null ? {} : { captured_at: timestamp(input.captured_at) }),
    collection: { status: text(collection.status), warning_count: Number(collection.warning_count) },
    validation: { status: text(validation.status), playback_verified: validation.playback_verified === true },
    matches, resources: resources.filter(r => commentators.some(c => c.name === r.author &&
      (r.kind !== 'live' || r.id === c.room_id))),
  }
}

// A table recording is listed once for the date/table, rather than under both matches.
export function resourcesForTable(data: ViewingData, date: string, table: Table, now = Date.now()): Resource[] {
  const ids = new Set(data.matches.filter(m => m.date === date && m.table === table).map(m => m.id))
  const today = new Date(now + 9 * 60 * 60 * 1000).toISOString().slice(0, 10)
  // Only legacy snapshots carry timestamps; current live status is queried independently.
  const age = data.captured_at == null ? NaN : now - Date.parse(data.captured_at)
  return data.resources.filter(resource => resource.match_ids.some(id => ids.has(id)) &&
    (resource.kind === 'replay' || (date === today && age >= 0 && age < 15 * 60 * 1000)))
}

export function commentatorEntries(data: ViewingData, date: string, table: Table, now = Date.now(), kind?: Resource['kind']) {
  const resources = resourcesForTable(data, date, table, now).filter(resource => !kind || resource.kind === kind)
  return commentators.map(commentator => {
    const found = resources.filter(r => r.author === commentator.name)
    const live = found.filter(r => r.kind === 'live')
    return { name: commentator.name, resources: live.length ? live : orderReplays(found.filter(r => r.kind === 'replay')) }
  })
}

export function formatDate(date: string, options: Intl.DateTimeFormatOptions): string {
  return new Intl.DateTimeFormat('zh-CN', { ...options, timeZone: 'Asia/Tokyo' }).format(new Date(`${date}T00:00:00+09:00`))
}

export function defaultMatchDate(data: ViewingData): string {
  return data.matches.filter(m => m.date <= data.reference_date).at(-1)?.date ?? data.matches[0]!.date
}

export function formatTime(timestamp: string): string {
  return new Intl.DateTimeFormat('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
    hourCycle: 'h23', timeZone: 'Asia/Shanghai' }).format(new Date(timestamp))
}
