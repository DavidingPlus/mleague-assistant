<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, shallowRef } from 'vue'
import { commentatorEntries, formatDate, formatTime, parseViewing } from './data'
import { portraitForPlayer } from './portraits'
import type { Table, ViewingData } from './data'

const data = shallowRef<ViewingData | null>(null)
const selectedDate = ref('')
const tableFilter = ref<'all' | Table>('all')
const loading = ref(true)
const error = ref('')
const source = ref('内置样本')
const baseUrl = import.meta.env.BASE_URL
const now = ref(Date.now())
const failedPortraits = ref(new Set<string>())
let clock: ReturnType<typeof setInterval>
let refresh: ReturnType<typeof setInterval>
const viewingEntries = (table: Table) => commentatorEntries(data.value!, selectedDate.value, table, now.value)
const dates = computed(() => [...new Set(data.value?.matches.map(m => m.date) ?? [])].sort())
const matches = computed(() => data.value?.matches.filter(m => m.date === selectedDate.value) ?? [])
const tables = computed(() => (['A', 'B'] as Table[]).filter(table =>
  (tableFilter.value === 'all' || tableFilter.value === table) && matches.value.some(m => m.table === table)))
const dayResources = computed(() => data.value?.resources.filter(r =>
  r.match_ids.some(id => matches.value.some(m => m.id === id))) ?? [])
const replayCount = computed(() => data.value?.resources.filter(r => r.kind === 'replay').length ?? 0)
const referenceLabel = computed(() => data.value ? formatDate(data.value.reference_date, { month: 'numeric', day: 'numeric' }) : '')

function useData(value: unknown, label: string) {
  const parsed = parseViewing(value)
  data.value = parsed
  selectedDate.value = parsed.matches.some(m => m.date === parsed.reference_date) ? parsed.reference_date : parsed.matches[0]!.date
  tableFilter.value = 'all'
  source.value = label
  error.value = ''
}

async function loadSample() {
  loading.value = true
  error.value = ''
  try {
    const response = await fetch(`${import.meta.env.BASE_URL}viewing.json`, { cache: 'no-store' })
    if (!response.ok) throw new Error('无法读取内置样本，请重试或导入 viewing.json。')
    useData(await response.json(), '内置样本')
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : 'JSON 加载失败。'
  } finally {
    loading.value = false
  }
}

async function refreshSample() {
  if (source.value !== '内置样本' || loading.value) return
  try {
    const response = await fetch(`${baseUrl}viewing.json`, { cache: 'no-store' })
    if (!response.ok) return
    const parsed = parseViewing(await response.json())
    if (source.value === '内置样本' && parsed.captured_at !== data.value?.captured_at) data.value = parsed
  } catch { /* Keep the last valid snapshot if an update fails. */ }
}

async function importFile(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  try {
    if (file.size > 2 * 1024 * 1024) throw new Error('请选择小于 2 MB 的 viewing.json。')
    useData(JSON.parse(await file.text()), '已导入 JSON')
  } catch (cause) {
    error.value = cause instanceof SyntaxError ? '文件不是有效的 JSON，请选择 CI 生成的 viewing.json。' :
      cause instanceof Error ? cause.message : '导入失败。'
  } finally {
    input.value = ''
  }
}

function selectDate(event: Event) {
  const input = event.target as HTMLInputElement
  const value = input.value
  if (value) selectedDate.value = value
  else input.value = selectedDate.value
}

onMounted(() => {
  loadSample()
  clock = setInterval(() => { now.value = Date.now() }, 30_000)
  refresh = setInterval(refreshSample, 60_000)
})
onUnmounted(() => { clearInterval(clock); clearInterval(refresh) })
</script>

<template>
  <header class="site-header">
    <div class="header-inner">
      <a class="brand" href="./" aria-label="M-League 观赛日历首页"><span class="brand-mark">M<span>·</span></span><span>M-LEAGUE<span class="brand-sub">观赛日历</span></span></a>
      <span class="spoiler-badge"><span class="small-diamond" />无剧透观赛</span>
    </div>
  </header>

  <main>
    <section class="intro">
      <div><p class="eyebrow">THE MATCHDAY EDIT</p><h1>只关心下一场好比赛。</h1><p class="intro-copy">赛程、出场阵容与观赛入口，在这里一起看。</p></div>
      <div class="data-actions"><span class="sample-label">{{ source }}</span><label class="button import-button" for="json-file"><span aria-hidden="true">↑</span> 导入 JSON</label><input id="json-file" class="file-input" type="file" accept=".json,application/json" :disabled="loading" @change="importFile" /></div>
    </section>

    <div v-if="error" class="error-message" role="alert"><span>{{ error }}{{ data ? ' 仍保留原有数据。' : '' }}</span><button type="button" @click="loadSample">重新加载样本</button></div>
    <div v-if="loading" class="empty-state" role="status">正在读取观赛数据…</div>

    <template v-if="data && !loading">
      <section class="snapshot-bar" aria-label="数据状态">
        <div><span class="status-dot" /><strong>采集成功</strong><span v-if="data.collection.warning_count" class="muted"> · {{ data.collection.warning_count }} 条来源告警</span><span class="snapshot-count">{{ data.matches.length }} 场赛程<span> / </span>{{ replayCount }} 个录播分段</span></div>
        <span class="snapshot-time">官网快照 <time :datetime="data.source_fetched_at">{{ formatTime(data.source_fetched_at) }}</time><span class="timezone">北京时间</span></span>
      </section>

      <section class="schedule" aria-label="比赛日程">
        <div class="section-heading"><div class="heading-title"><h2>比赛日程</h2><span>比赛日期按日本时间</span></div><button class="text-button" type="button" @click="selectedDate = data.reference_date; tableFilter = 'all'">参考日 · {{ referenceLabel }} <span aria-hidden="true">↗</span></button></div>
        <nav class="date-strip" aria-label="选择比赛日"><button v-for="date in dates" :key="date" type="button" class="date-button" :class="{ active: date === selectedDate }" :aria-pressed="date === selectedDate" :aria-label="date" @click="selectedDate = date"><span>{{ formatDate(date, { weekday: 'short' }) }}</span><strong>{{ date.slice(5).replace('-', '.') }}</strong><span class="date-dot" :class="{ 'has-replay': data.resources.some(r => r.kind === 'replay' && r.match_ids.some(id => data!.matches.some(m => m.id === id && m.date === date))) }" /></button></nav>
        <div class="day-toolbar"><div class="day-title"><h3>{{ formatDate(selectedDate, { month: 'long', day: 'numeric' }) }}</h3><span>{{ formatDate(selectedDate, { weekday: 'long' }) }} · {{ matches.length }} 场</span><label class="calendar-picker"><span class="sr-only">选择日期</span><input :value="selectedDate" type="date" :min="dates[0]" :max="dates[dates.length - 1]" aria-label="选择日期" @change="selectDate" /></label></div><div class="table-filters" role="group" aria-label="筛选桌号"><button v-for="filter in (['all', 'A', 'B'] as const)" :key="filter" type="button" :class="{ active: tableFilter === filter }" :aria-pressed="tableFilter === filter" @click="tableFilter = filter">{{ filter === 'all' ? '全部' : `${filter} 桌` }}</button></div></div>

        <div v-if="!tables.length" class="empty-state"><span class="empty-tile" aria-hidden="true">M</span><h3>{{ matches.length ? '该桌暂无赛程' : '这一天暂无赛程' }}</h3><p>当前数据没有符合条件的比赛，试试其他日期或桌号。</p></div>
        <div v-else class="table-grid">
          <article v-for="table in tables" :key="table" class="table-card">
            <header class="table-heading"><div class="table-name"><span class="table-letter" :class="{ secondary: table === 'B' }">{{ table }}</span><div><h3>{{ table }} 桌</h3><span>{{ matches.filter(m => m.table === table).length }} 场比赛</span></div></div><span class="table-label">M-LEAGUE</span></header>
            <section v-for="match in matches.filter(m => m.table === table)" :key="match.id" class="match" :aria-label="`${table}桌第${match.round}场`">
              <div class="match-heading"><h4><span class="round-number">0{{ match.round }}</span>第{{ match.round === 1 ? '一' : '二' }}场</h4><span class="lineup-tag" :class="{ pending: match.players.some(p => !p.id || !p.name) }">{{ match.players.every(p => p.id && p.name) ? '阵容已公布' : '阵容待公布' }}</span></div>
              <ul class="player-list"><li v-for="player in match.players" :key="player.team_id"><img v-if="portraitForPlayer(player.id) && !failedPortraits.has(player.id!)" class="player-portrait" :src="`${baseUrl}${portraitForPlayer(player.id)}`" :alt="`${player.name}的照片`" width="48" height="64" loading="lazy" @error="failedPortraits.add(player.id!)" /><span v-else class="team-icon" :class="player.slug" aria-hidden="true">{{ player.name?.trim().slice(0, 1) || '—' }}</span><span class="player-info"><strong :class="{ 'pending-name': !player.id || !player.name }">{{ player.id && player.name ? player.name : '选手待公布' }}</strong><span>{{ player.team }}</span></span></li></ul>
            </section>
            <footer class="watch-section">
              <div class="watch-heading"><h4>观赛入口</h4><span>斗鱼</span></div>
              <div class="watch-links">
                <div v-for="entry in viewingEntries(table)" :key="entry.name" class="commentator-entry">
                  <span class="commentator-name">{{ entry.name }}</span>
                  <template v-if="entry.resources.length">
                    <a v-for="(resource, index) in entry.resources" :key="`${resource.kind}/${resource.id}`" :href="resource.url" target="_blank" rel="noopener noreferrer" :aria-label="`${entry.name} ${resource.kind === 'live' ? '直播' : '回放'} ${index + 1}，新窗口打开斗鱼`">
                      {{ resource.kind === 'live' ? '直播' : '回放' }}<span v-if="entry.resources.length > 1">{{ index + 1 }}</span><span v-if="resource.granularity === 'event_session'" class="resource-scope">未分桌 / 双屏</span><span aria-hidden="true">↗</span>
                    </a>
                  </template>
                  <button v-else type="button" disabled :aria-label="`${entry.name} 暂无对应资源`">暂无资源</button>
                </div>
                <p>按当日场次匹配 · 回放可能为分段 · 直播状态超过 15 分钟需更新数据</p>
              </div>
            </footer>
          </article>
        </div>
      </section>

      <aside class="data-note"><span class="note-symbol" aria-hidden="true">i</span><div><strong>{{ dayResources.some(r => r.kind === 'replay') ? '录播按当日桌号展示' : '入口与阵容以这份数据快照为准' }}</strong><p>未公布的选手保留待定。入口已核对元数据，仍不代表整场完整覆盖或实际播放已验证。</p></div></aside>
      <footer class="page-footer"><span>M-LEAGUE 观赛日历 <span class="footer-divider">/</span> 简单看比赛 · <a :href="`${baseUrl}players/sources.json`" target="_blank" rel="noopener noreferrer">选手照片来源</a></span><span>采集于 {{ formatTime(data.captured_at) }} · 北京时间<button class="text-button" type="button" @click="loadSample">恢复内置样本</button></span></footer>
    </template>
  </main>
</template>
