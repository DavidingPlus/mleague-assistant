<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, shallowRef, watch } from 'vue'
import { commentatorEntries, defaultMatchDate, formatDate, formatTime, parseViewing } from './data'
import { portraitForPlayer } from './portraits'
import { GITHUB_DATA_URL, SYNC_INTERVAL_MS, cacheSnapshot, fetchSnapshot, isNewerOrEqual, readCachedSnapshot } from './sync'
import teams from './teams.json'
import commentators from './commentators.json'
import { fetchRoomStatus, liveStateLabels } from './live'
import type { RoomStatus } from './live'
import type { Table, ViewingData } from './data'

const baseUrl = import.meta.env.BASE_URL
const data = shallowRef<ViewingData | null>(null)
const selectedDate = ref('')
const tableFilter = ref<'all' | Table>('all')
const loading = ref(true)
const error = ref('')
const source = ref('内置数据')
const syncing = ref(false)
const syncState = ref<'checking' | 'online' | 'offline' | 'imported'>('checking')
const syncMessage = ref('正在检查 GitHub 最新数据…')
const lastCheckedAt = ref<string | null>(null)
const lastSuccessfulSync = ref<string | null>(null)
const now = ref(Date.now())
const failedPortraits = ref(new Set<string>())
const liveRooms = ref<((typeof commentators)[number] & RoomStatus)[]>(commentators.map(room => ({
  ...room, roomId: room.room_id, state: 'checking', checkedAt: null,
})))
const checkingLive = computed(() => liveRooms.value.some(room => room.state === 'checking'))
let clock: ReturnType<typeof setInterval>
let refresh: ReturnType<typeof setInterval>
const dates = computed(() => [...new Set(data.value?.matches.map(m => m.date) ?? [])].sort())
const months = computed(() => [...new Set(dates.value.map(d => d.slice(0, 7)))])
const monthDates = computed(() => dates.value.filter(d => d.startsWith(selectedDate.value.slice(0, 7))))
const matches = computed(() => data.value?.matches.filter(m => m.date === selectedDate.value) ?? [])
const tables = computed(() => (['A', 'B'] as Table[]).filter(t => (tableFilter.value === 'all' || tableFilter.value === t) && matches.value.some(m => m.table === t)))
const replayCount = computed(() => data.value?.resources.filter(r => r.kind === 'replay').length ?? 0)
const seasonYear = computed(() => data.value?.season?.year ?? Number(dates.value[0]?.slice(0, 4) || 2026))
const stale = computed(() => data.value && now.value - Date.parse(data.value.captured_at) >= 15 * 60 * 1000)
const replayDates = computed(() => {
  const byId = new Map(data.value?.matches.map(m => [m.id, m.date]))
  return new Set(data.value?.resources.filter(r => r.kind === 'replay').flatMap(r => r.match_ids.map(id => byId.get(id))))
})
const viewingEntries = (table: Table) => commentatorEntries(data.value!, selectedDate.value, table, now.value, 'replay')
const teamLogo = (slug: string) => Object.hasOwn(teams, slug) ? teams[slug as keyof typeof teams].image : null

async function refreshLiveRooms() {
  liveRooms.value = commentators.map(room => ({ ...room, roomId: room.room_id, state: 'checking', checkedAt: null }))
  await Promise.all(commentators.map(async room => {
    const status = await fetchRoomStatus(room.room_id, baseUrl)
    const index = liveRooms.value.findIndex(item => item.room_id === room.room_id)
    liveRooms.value[index] = { ...room, ...status }
  }))
}

function useData(value: unknown, label: string) {
  const parsed = parseViewing(value)
  data.value = parsed
  selectedDate.value = defaultMatchDate(parsed)
  tableFilter.value = 'all'
  source.value = label
  error.value = ''
}
function applyUpdate(parsed: ViewingData, label: string) {
  data.value = parsed
  if (!parsed.matches.some(m => m.date === selectedDate.value)) {
    selectedDate.value = defaultMatchDate(parsed)
  }
  source.value = label
  error.value = ''
}
async function loadSample() {
  loading.value = true
  error.value = ''
  source.value = '内置数据'
  try {
    const cached = readCachedSnapshot(window.localStorage)
    if (cached && isNewerOrEqual(cached.data, data.value)) applyUpdate(cached.data, '本地缓存')
  } catch { /* Storage may be unavailable in private or restricted browsing. */ }
  try {
    const local = await fetchSnapshot(`${baseUrl}viewing.json`)
    if (isNewerOrEqual(local.data, data.value)) applyUpdate(local.data, '内置数据')
  } catch { /* The GitHub request can still recover if the bundled file is unavailable. */ }
  loading.value = false
  await syncGitHub()
  if (!data.value) error.value = '无法读取观赛数据，请检查网络后重试，或导入已有数据。'
}
async function syncGitHub() {
  if (source.value === '已导入数据' || syncing.value) return
  syncing.value = true
  syncState.value = 'checking'
  syncMessage.value = '正在检查 GitHub 最新数据…'
  try {
    const snapshot = await fetchSnapshot(`${GITHUB_DATA_URL}?sync=${Date.now()}`)
    if (source.value === '已导入数据') return
    lastSuccessfulSync.value = new Date().toISOString()
    syncState.value = 'online'
    if (isNewerOrEqual(snapshot.data, data.value)) {
      applyUpdate(snapshot.data, 'GitHub 数据')
      let cached = false
      try { cached = cacheSnapshot(snapshot, window.localStorage) } catch { /* Keep the valid data in memory. */ }
      syncMessage.value = cached ? '已与 GitHub 同步' : '已与 GitHub 同步；浏览器未能保存离线缓存'
    } else syncMessage.value = '已检查 GitHub，保留本地较新的数据'
  } catch {
    if (source.value !== '已导入数据') {
      syncState.value = 'offline'
      syncMessage.value = data.value ? '暂时无法同步 GitHub，继续使用已有数据' : '暂时无法连接 GitHub'
    }
  } finally {
    lastCheckedAt.value = new Date().toISOString()
    syncing.value = false
  }
}
async function importFile(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  try {
    if (file.size > 5 * 1024 * 1024) throw new Error('请选择小于 5 MB 的观赛数据文件。')
    useData(JSON.parse(await file.text()), '已导入数据')
    syncState.value = 'imported'
    syncMessage.value = '正在使用手动导入的数据，自动同步已暂停'
  } catch (cause) { error.value = cause instanceof SyntaxError ? '请选择有效的 viewing.json 文件。' : cause instanceof Error ? cause.message : '导入失败。' }
  finally { input.value = '' }
}
function selectMonth(month: string) {
  const date = dates.value.find(d => d.startsWith(month))
  if (date) selectedDate.value = date
}
function moveMonth(offset: number) {
  const month = months.value[months.value.indexOf(selectedDate.value.slice(0, 7)) + offset]
  if (month) selectMonth(month)
}
function selectDate(event: Event) {
  const input = event.target as HTMLInputElement
  if (input.value) selectedDate.value = input.value
  else input.value = selectedDate.value
}
watch(selectedDate, async () => {
  await nextTick()
  document.querySelector('.date-button.active')?.scrollIntoView({ block: 'nearest', inline: 'center' })
})
onMounted(() => {
  loadSample()
  refreshLiveRooms()
  clock = setInterval(() => { now.value = Date.now() }, 30_000)
  refresh = setInterval(syncGitHub, SYNC_INTERVAL_MS)
})
onUnmounted(() => { clearInterval(clock); clearInterval(refresh) })
</script>

<template>
  <header class="site-header"><div class="header-inner">
    <a class="brand" href="./" aria-label="M.League 观赛手帖首页"><img :src="`${baseUrl}league/logo.svg`" alt="M.LEAGUE" width="180" height="46" /><span>观赛手帖</span></a>
    <div class="header-caption">赛程 <i /> 阵容 <i /> 回放</div>
    <span class="spoiler-badge"><span class="status-dot" />无剧透模式</span>
  </div></header>
  <section class="season-hero" aria-label="赛季介绍"><div class="hero-inner">
    <div class="hero-copy"><p class="eyebrow">麻雀プロリーグ戦 / 立直麻将职业联赛</p><p class="season-title">{{ seasonYear }}<span>—</span>{{ String(seasonYear + 1).slice(-2) }} SEASON</p><h1>M.LEAGUE<br />全赛季观赛手帖</h1><p class="intro-copy">白桌与黑桌，十支战队。按比赛日查看出场阵容，选择熟悉的中文解说。</p><a class="hero-link" href="#schedule">进入观赛日历 <span aria-hidden="true">↘</span></a></div>
    <div class="table-art" aria-hidden="true"><div class="art-orbit" /><span class="wind wind-east">東</span><span class="wind wind-south">南</span><span class="wind wind-west">西</span><span class="wind wind-north">北</span><div class="art-center"><span>M.</span><small>THE NEXT HAND</small></div><span class="art-caption">一打に、すべてを。</span></div>
  </div><div class="team-rail" aria-label="本赛季参赛战队"><div v-for="(team, slug) in teams" :key="slug" :title="team.name"><img :src="`${baseUrl}${team.image}`" :alt="team.name" width="80" height="52" /></div></div></section>
  <main>
    <section class="live-rooms" aria-labelledby="live-rooms-title">
      <div class="live-rooms-heading">
        <div>
          <h2 id="live-rooms-title">主播当前直播状态</h2>
          <p>打开页面时查询，可手动刷新。房间状态与所选比赛日期无关。</p>
        </div><button class="text-button" type="button" :disabled="checkingLive" @click="refreshLiveRooms">{{
          checkingLive ? '查询中…' : '刷新直播状态' }}</button>
      </div>
      <div class="live-room-grid">
        <article v-for="room in liveRooms" :key="room.room_id" class="live-room" :class="room.state">
          <div><strong>{{ room.name }}</strong><span class="room-status" role="status" aria-live="polite">{{
            liveStateLabels[room.state] }}</span><small v-if="room.checkedAt">查询于 {{ formatTime(room.checkedAt)
              }}（北京时间）</small><small v-else-if="room.state === 'unknown'">暂时无法确认，可进入直播间查看</small></div>
          <a :href="`https://www.douyu.com/${room.room_id}`" target="_blank" rel="noopener noreferrer"
            :aria-label="`${room.name}直播间，新窗口打开斗鱼`">{{ room.state === 'live' ? '观看直播' : '进入直播间' }} ↗</a>
        </article>
      </div>
      <p class="live-room-note">主播开播不代表正在转播当前所选比赛。</p>
    </section>
    <div v-if="error" class="error-message" role="alert"><span>{{ error }}{{ data ? ' 保留原有数据。' : '' }}</span><button type="button" @click="loadSample">重试</button></div>
    <div v-if="loading" class="empty-state" role="status">正在整理牌桌与赛程…</div>
    <template v-if="data && !loading">
      <section id="schedule" class="schedule" aria-label="比赛日程">
        <div class="sync-status" :class="{ warning: syncState === 'offline' || stale }" role="status" aria-live="polite"><div><strong>{{ syncMessage }}</strong><span v-if="lastCheckedAt">最近检查 {{ formatTime(lastCheckedAt) }}（北京时间）</span><span>数据采集于 {{ formatTime(data.captured_at) }}（北京时间）</span><p v-if="stale">这份赛程与回放快照已超过 15 分钟，等待下一次采集更新；主播当前状态见上方。</p></div><button class="text-button" type="button" :disabled="syncing" @click="source === '已导入数据' ? loadSample() : syncGitHub()">{{ syncing ? '同步中…' : source === '已导入数据' ? '恢复自动同步' : '立即同步' }}</button></div>
        <div class="section-heading"><div><p class="eyebrow">THE SEASON, ONE DAY AT A TIME</p><h2>观赛日历<span>{{ data.matches.length }} 场赛程 · {{ replayCount }} 个回放分段</span></h2></div><button class="text-button reference-button" type="button" @click="selectedDate = data.reference_date; tableFilter = 'all'">回到参考日 <span aria-hidden="true">↗</span></button></div>
        <div class="calendar-panel"><div class="month-toolbar"><div class="month-navigation"><button type="button" aria-label="上个月" :disabled="months.indexOf(selectedDate.slice(0, 7)) <= 0" @click="moveMonth(-1)">←</button><label><span class="sr-only">选择月份</span><select :value="selectedDate.slice(0, 7)" aria-label="选择月份" @change="selectMonth(($event.target as HTMLSelectElement).value)"><option v-for="month in months" :key="month" :value="month">{{ month.slice(0, 4) }} 年 {{ Number(month.slice(5)) }} 月</option></select></label><button type="button" aria-label="下个月" :disabled="months.indexOf(selectedDate.slice(0, 7)) >= months.length - 1" @click="moveMonth(1)">→</button></div><span class="calendar-legend"><span class="date-dot has-replay" />有回放 <span class="date-dot" />赛程日期按日本时间</span></div>
          <nav class="date-strip" aria-label="选择比赛日"><button v-for="date in monthDates" :key="date" type="button" class="date-button" :class="{ active: date === selectedDate }" :aria-pressed="date === selectedDate" :aria-label="date" @click="selectedDate = date"><span>{{ formatDate(date, { weekday: 'short' }) }}</span><strong>{{ date.slice(8) }}</strong><span class="date-dot" :class="{ 'has-replay': replayDates.has(date) }" /></button></nav>
        </div>
        <div class="day-toolbar"><div class="day-title"><h3>{{ formatDate(selectedDate, { month: 'long', day: 'numeric' }) }}</h3><span>{{ formatDate(selectedDate, { weekday: 'long' }) }} / {{ matches.length }} 场比赛</span><label class="calendar-picker"><span class="sr-only">选择日期</span><input :value="selectedDate" type="date" :min="dates[0]" :max="dates[dates.length - 1]" aria-label="选择日期" @change="selectDate" /></label></div><div class="table-filters" role="group" aria-label="筛选桌号"><button v-for="filter in (['all', 'A', 'B'] as const)" :key="filter" type="button" :class="{ active: tableFilter === filter }" :aria-pressed="tableFilter === filter" @click="tableFilter = filter">{{ filter === 'all' ? '全部牌桌' : `${filter} 桌` }}</button></div></div>
        <div v-if="!tables.length" class="empty-state"><span class="empty-tile" aria-hidden="true">發</span><h3>{{ matches.length ? '这张牌桌暂时休息' : '今天没有排定比赛' }}</h3><p>选择其他比赛日，或去回看一场好牌局。</p></div>
        <div v-else class="table-grid"><article v-for="table in tables" :key="table" class="table-card" :class="{ 'black-table': table === 'B' }">
          <header class="table-heading"><div class="table-name"><span class="table-letter">{{ table }}</span><div><p>{{ table === 'A' ? 'WHITE TABLE' : 'BLACK TABLE' }}</p><h3>{{ table === 'A' ? '白桌' : '黑桌' }}<span>{{ matches.filter(m => m.table === table).length }} 场对局</span></h3></div></div><span class="table-label">M.LEAGUE / {{ String(seasonYear).slice(-2) }}—{{ String(seasonYear + 1).slice(-2) }}</span></header>
          <div class="round-grid"><section v-for="match in matches.filter(m => m.table === table)" :key="match.id" class="match" :aria-label="`${table}桌第${match.round}场`">
            <div class="match-heading"><h4><span class="round-number">0{{ match.round }}</span>第{{ match.round === 1 ? '一' : '二' }}场</h4><span class="lineup-tag" :class="{ pending: match.players.some(p => !p.id || !p.name) }">{{ match.players.every(p => p.id && p.name) ? '出场阵容' : '阵容待公布' }}</span></div>
            <ul class="player-list"><li v-for="player in match.players" :key="player.team_id" class="player-card" :class="player.slug"><div class="portrait-frame"><img v-if="portraitForPlayer(player.id) && !failedPortraits.has(player.id!)" class="player-portrait" :src="`${baseUrl}${portraitForPlayer(player.id)}`" :alt="`${player.name}的照片`" width="640" height="960" loading="lazy" @error="failedPortraits.add(player.id!)" /><div v-else class="portrait-placeholder"><span>?</span><small>LINEUP TBA</small></div><span v-if="teamLogo(player.slug)" class="team-logo"><img :src="`${baseUrl}${teamLogo(player.slug)}`" :alt="player.team" width="44" height="38" /></span></div><div class="player-info"><strong :class="{ 'pending-name': !player.id || !player.name }">{{ player.id && player.name ? player.name : '选手待公布' }}</strong><span>{{ player.team }}</span></div></li></ul>
          </section></div>
          <footer class="watch-section"><div class="watch-heading"><span class="play-icon" aria-hidden="true">▶</span><div><h4>选择你的解说席</h4><p>当前所选比赛的回放</p></div></div><div class="watch-links"><div v-for="entry in viewingEntries(table)" :key="entry.name" class="commentator-entry"><span class="commentator-name">{{ entry.name }}</span><div class="commentator-resources"><template v-if="entry.resources.length"><a v-for="(resource, index) in entry.resources" :key="`${resource.kind}/${resource.id}`" :href="resource.url" target="_blank" rel="noopener noreferrer" :aria-label="`${entry.name} ${resource.kind === 'live' ? '直播' : '回放'} ${index + 1}，新窗口打开斗鱼`"><span v-if="resource.kind === 'live'" class="live-dot" />{{ resource.kind === 'live' ? '正在直播' : '回放' }}<span v-if="entry.resources.length > 1">{{ String(index + 1).padStart(2, '0') }}</span><span v-if="resource.granularity === 'event_session'" class="resource-scope">未分桌 / 双屏</span><span aria-hidden="true">↗</span></a></template><button v-else type="button" disabled :aria-label="`${entry.name} 暂无对应资源`">暂无对应资源</button></div></div></div></footer>
        </article></div>
      </section>
      <aside class="data-note"><span aria-hidden="true">※</span><p>只展示阵容，不展示赛果。回放可能为分段；未找到的入口保留灰色。当前直播状态在打开页面时单独查询，历史回放按所选日期展示。</p></aside>
      <footer class="page-footer"><div><strong>M.LEAGUE 观赛手帖</strong><p>球迷制作的观赛助手 · <a :href="`${baseUrl}players/sources.json`" target="_blank" rel="noopener noreferrer">选手照片来源</a></p></div><div class="update-info"><span>{{ source }} · 采集于 {{ formatTime(data.captured_at) }}（北京时间）</span><span v-if="lastSuccessfulSync" class="sync-last-success">上次成功检查 GitHub：{{ formatTime(lastSuccessfulSync) }}</span><details class="data-tools"><summary>数据更新</summary><div><label class="button import-button" for="json-file">导入观赛数据</label><input id="json-file" class="file-input" type="file" accept=".json,application/json" @change="importFile" /><button class="text-button" type="button" @click="loadSample">恢复自动同步</button><span v-if="data.collection.warning_count">{{ data.collection.warning_count }} 条来源告警</span></div></details></div></footer>
    </template>
  </main>
</template>
