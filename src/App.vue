<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, shallowRef, watch } from 'vue'
import { commentatorEntries, defaultMatchDate, formatDate } from './data'
import { portraitForPlayer } from './portraits'
import { fetchSnapshot } from './snapshot'
import teams from './teams.json'
import commentators from './commentators.json'
import { fetchRoomStatus, liveStateLabels } from './live'
import type { RoomStatus } from './live'
import type { Player, Table, ViewingData } from './data'
import TeamBrowser from './TeamBrowser.vue'
import PlayerMatches from './PlayerMatches.vue'

const baseUrl = import.meta.env.BASE_URL
const snapshotUrl = import.meta.env.VITE_VIEWING_URL?.trim()
const copyrightYear = new Date().getFullYear()
const data = shallowRef<ViewingData | null>(null)
const selectedDate = ref('')
const selectedPlayer = shallowRef<Player | null>(null)
const tableFilter = ref<'all' | Table>('all')
const loading = ref(true)
const error = ref('')
const now = ref(Date.now())
const failedPortraits = ref(new Set<string>())
const liveRooms = ref<((typeof commentators)[number] & RoomStatus)[]>(commentators.map(room => ({
  ...room, roomId: room.room_id, state: 'checking', checkedAt: null,
})))
const checkingLive = computed(() => liveRooms.value.some(room => room.state === 'checking'))
let clock: ReturnType<typeof setInterval>
let refreshClock: ReturnType<typeof setInterval>
let snapshotPending = false
let lastRefresh = 0
const dates = computed(() => [...new Set(data.value?.matches.map(m => m.date) ?? [])].sort())
const months = computed(() => [...new Set(dates.value.map(d => d.slice(0, 7)))])
const monthDates = computed(() => dates.value.filter(d => d.startsWith(selectedDate.value.slice(0, 7))))
const matches = computed(() => data.value?.matches.filter(m => m.date === selectedDate.value) ?? [])
const tables = computed(() => (['A', 'B'] as Table[]).filter(t => (tableFilter.value === 'all' || tableFilter.value === t) && matches.value.some(m => m.table === t)))
const replayCount = computed(() => data.value?.resources.filter(r => r.kind === 'replay').length ?? 0)
const staleSnapshot = computed(() => data.value?.captured_at && now.value - Date.parse(data.value.captured_at) > 24 * 60 * 60_000)
const seasonYear = computed(() => data.value?.season?.year ?? Number(dates.value[0]?.slice(0, 4) || 2026))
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

function applyUpdate(parsed: ViewingData) {
  data.value = parsed
  if (!parsed.matches.some(m => m.date === selectedDate.value)) {
    selectedDate.value = defaultMatchDate(parsed)
  }
  error.value = ''
}
async function loadSiteData() {
  if (snapshotPending) return
  snapshotPending = true
  loading.value = !data.value
  error.value = ''
  try {
    applyUpdate(await fetchSnapshot(baseUrl, fetch, snapshotUrl))
  } catch (cause) { error.value = cause instanceof Error && cause.message.startsWith('暂无观赛数据') ? cause.message : '无法读取观赛数据，请检查网络后重试。' }
  finally { loading.value = false; snapshotPending = false; lastRefresh = Date.now() }
}
function goToToday() {
  selectedDate.value = new Date(Date.now() + 9 * 60 * 60 * 1000).toISOString().slice(0, 10)
  tableFilter.value = 'all'
}
async function selectPlayer(player: Player) {
  selectedPlayer.value = player
  await nextTick()
  document.getElementById('player-results')?.scrollIntoView({ block: 'start' })
}
async function returnToCalendar() {
  selectedPlayer.value = null
  await nextTick()
  document.getElementById('schedule')?.scrollIntoView({ block: 'start' })
  document.getElementById('calendar-title')?.focus({ preventScroll: true })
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
  loadSiteData()
  refreshLiveRooms()
  clock = setInterval(() => { now.value = Date.now() }, 30_000)
  refreshClock = setInterval(() => { if (!document.hidden && (!data.value || Date.now() - lastRefresh >= 10 * 60_000)) loadSiteData() }, 10_000)
})
onUnmounted(() => { clearInterval(clock); clearInterval(refreshClock) })
</script>

<template>
  <header class="site-header"><div class="header-inner">
    <a class="brand" href="./" aria-label="M.League 观赛手帖首页"><img :src="`${baseUrl}league/logo.svg`" alt="M.LEAGUE" width="180" height="46" /><span>观赛手帖</span></a>
    <div class="header-caption">赛程 <i /> 阵容 <i /> 回放</div>
    <div class="header-actions">
      <span class="spoiler-badge"><span class="status-dot" />无剧透模式</span>
      <a class="github-link" href="https://github.com/DavidingPlus/mleague-assistant" target="_blank" rel="noopener noreferrer" aria-label="在 GitHub 查看项目源码，新窗口打开" title="GitHub 项目仓库">
        <svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" focusable="false"><path d="M12 .297C5.37.297 0 5.67 0 12.297c0 5.303 3.438 9.8 8.205 11.385.6.113.82-.258.82-.577 0-.285-.01-1.04-.015-2.04-3.338.724-4.043-1.61-4.043-1.61-.546-1.387-1.333-1.756-1.333-1.756-1.09-.745.083-.729.083-.729 1.205.084 1.838 1.237 1.838 1.237 1.07 1.835 2.809 1.305 3.495.998.108-.776.418-1.305.762-1.605-2.665-.3-5.467-1.334-5.467-5.93 0-1.31.465-2.38 1.235-3.22-.135-.303-.54-1.523.105-3.176 0 0 1.005-.322 3.3 1.23.96-.267 1.98-.399 3-.405 1.02.006 2.04.138 3 .405 2.28-1.552 3.285-1.23 3.285-1.23.645 1.653.24 2.873.12 3.176.765.84 1.23 1.91 1.23 3.22 0 4.61-2.805 5.625-5.475 5.92.42.36.81 1.096.81 2.22 0 1.606-.015 2.896-.015 3.286 0 .315.21.69.825.57C20.565 22.092 24 17.592 24 12.297c0-6.627-5.373-12-12-12" /></svg>
      </a>
    </div>
  </div></header>
  <section class="season-hero" aria-label="赛季介绍"><div class="hero-inner">
    <div class="hero-copy"><p class="eyebrow">麻雀プロリーグ戦 / 立直麻将职业联赛</p><p class="season-title">{{ seasonYear }}<span>—</span>{{ String(seasonYear + 1).slice(-2) }} SEASON</p><h1>M.LEAGUE<br />全赛季观赛手帖</h1><p class="intro-copy">白桌与黑桌，十支战队。按比赛日查看出场阵容，选择熟悉的中文解说。</p><a class="hero-link" href="#schedule" @click.prevent="returnToCalendar">进入观赛日历 <span aria-hidden="true">↘</span></a></div>
    <div class="table-art" aria-hidden="true"><div class="art-orbit" /><span class="wind wind-east">東</span><span class="wind wind-south">南</span><span class="wind wind-west">西</span><span class="wind wind-north">北</span><div class="art-center"><span>M.</span><small>THE NEXT HAND</small></div><span class="art-caption">一打に、すべてを。</span></div>
  </div></section>
  <TeamBrowser :data="data" :selected="selectedPlayer" @select="selectPlayer" />
  <main>
    <section class="live-rooms" aria-labelledby="live-rooms-title">
      <div class="live-rooms-heading">
        <h2 id="live-rooms-title">主播当前直播状态</h2>
        <button class="text-button" type="button" :disabled="checkingLive" @click="refreshLiveRooms">{{
          checkingLive ? '查询中…' : '刷新直播状态' }}</button>
      </div>
      <div class="live-room-grid">
        <article v-for="room in liveRooms" :key="room.room_id" class="live-room" :class="room.state">
          <div><strong>{{ room.name }}</strong><span class="room-status" role="status" aria-live="polite">{{
            liveStateLabels[room.state] }}</span><small v-if="!room.checkedAt && room.state === 'unknown'">暂时无法确认，可进入直播间查看</small></div>
          <a :href="`https://www.douyu.com/${room.room_id}`" target="_blank" rel="noopener noreferrer"
            :aria-label="`${room.name}直播间，新窗口打开斗鱼`">{{ room.state === 'live' ? '观看直播' : '进入直播间' }} ↗</a>
        </article>
      </div>
    </section>
    <div v-if="error" class="error-message" role="alert"><span>{{ error }}{{ data ? ' 保留原有数据。' : '' }}</span><button type="button" @click="loadSiteData">重试</button></div>
    <div v-if="staleSnapshot" class="error-message" role="status">观赛数据超过 24 小时未更新，赛程和回放可能已过期。</div>
    <div v-if="loading" class="empty-state" role="status">正在整理牌桌与赛程…</div>
    <template v-if="data && !loading">
      <PlayerMatches v-if="selectedPlayer" :data="data" :player="selectedPlayer" @back="returnToCalendar" />
      <section v-show="!selectedPlayer" id="schedule" class="schedule" aria-label="比赛日程">
        <div class="section-heading"><div><p class="eyebrow">THE SEASON, ONE DAY AT A TIME</p><h2 id="calendar-title" tabindex="-1">观赛日历<span>{{ data.matches.length }} 场赛程 · {{ replayCount }} 个回放分段</span></h2></div><button class="text-button reference-button" type="button" @click="goToToday">回到今天 <span aria-hidden="true">↗</span></button></div>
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
          <footer class="watch-section"><div class="watch-heading"><span class="play-icon" aria-hidden="true">▶</span><h4>选择你的解说席</h4></div><div class="watch-links"><div v-for="entry in viewingEntries(table)" :key="entry.name" class="commentator-entry"><span class="commentator-name">{{ entry.name }}</span><div class="commentator-resources"><template v-if="entry.resources.length"><a v-for="(resource, index) in entry.resources" :key="`${resource.kind}/${resource.id}`" :href="resource.url" target="_blank" rel="noopener noreferrer" :aria-label="`${entry.name} ${resource.kind === 'live' ? '直播' : '回放'} ${index + 1}，新窗口打开斗鱼`"><span v-if="resource.kind === 'live'" class="live-dot" />{{ resource.kind === 'live' ? '正在直播' : '回放' }}<span v-if="entry.resources.length > 1">{{ String(index + 1).padStart(2, '0') }}</span><span v-if="resource.uncertainOrder" class="resource-scope">顺序待核</span><span v-if="resource.granularity === 'event_session'" class="resource-scope">未分桌 / 双屏</span><span aria-hidden="true">↗</span></a></template><button v-else type="button" disabled :aria-label="`${entry.name} 暂无对应资源`">暂无对应资源</button></div></div></div></footer>
        </article></div>
      </section>
    </template>
    <footer class="page-footer">
      <strong>M.LEAGUE 观赛手帖</strong>
      <p>球迷制作的观赛助手</p>
      <div class="copyright">
        <div class="copyright-credit">
          <span>Copyright © 2026~{{ copyrightYear }}</span>
          <span class="copyright-author"><a href="https://davidingplus.cn" target="_blank" rel="noopener noreferrer">DavidingPlus</a> <span class="copyright-heart" aria-hidden="true">&</span> <a href="https://github.com/TzNzM" target="_blank" rel="noopener noreferrer">TzNzM</a></span>
        </div>
        <span class="copyright-divider" aria-hidden="true"></span>
        <div class="copyright-records">
          <a href="https://beian.miit.gov.cn/" target="_blank" rel="noopener noreferrer">蜀ICP备2024088070号</a>
          <span class="copyright-divider" aria-hidden="true"></span>
          <a class="copyright-police" href="https://beian.mps.gov.cn/#/query/webSearch?code=51019002011222" target="_blank" rel="noopener noreferrer">
            <img :src="`${baseUrl}assets/mps.png`" alt="" width="16" height="16" />
            <span>川公网安备51019002011222号</span>
          </a>
        </div>
      </div>
    </footer>
  </main>
</template>
