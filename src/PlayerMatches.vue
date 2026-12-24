<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import commentators from './commentators.json'
import { formatDate } from './data'
import { matchesForPlayer, playerKey } from './players'
import { portraitForPlayer } from './portraits'
import type { Player, ViewingData } from './data'

const props = defineProps<{ data: ViewingData; player: Player }>()
const emit = defineEmits<{ back: [] }>()
const baseUrl = import.meta.env.BASE_URL
const onlyReplays = ref(false)
const visibleCount = ref(12)
const heading = ref<HTMLElement | null>(null)
const photoFailed = ref(false)
const results = computed(() => matchesForPlayer(props.data, props.player))
const replayMatches = computed(() => results.value.filter(row => row.replays.length))
const filtered = computed(() => onlyReplays.value ? replayMatches.value : results.value)
const visible = computed(() => filtered.value.slice(0, visibleCount.value))
const seasonYear = computed(() => props.data.season?.year ?? Number(props.data.matches[0]!.date.slice(0, 4)))
async function focusHeading() { await nextTick(); heading.value?.focus({ preventScroll: true }) }
watch(() => playerKey(props.player), () => { onlyReplays.value = false; visibleCount.value = 12; photoFailed.value = false; focusHeading() })
watch(onlyReplays, () => { visibleCount.value = 12 })
onMounted(focusHeading)
</script>

<template>
  <section id="player-results" class="player-results" aria-labelledby="player-results-title">
    <div class="player-search-heading"><div class="selected-player">
      <img v-if="portraitForPlayer(player.id) && !photoFailed" :src="`${baseUrl}${portraitForPlayer(player.id)}`" :alt="`${player.name}的照片`" width="80" height="120" @error="photoFailed = true" />
      <div><p class="eyebrow">{{ seasonYear }}—{{ String(seasonYear + 1).slice(-2) }} / {{ player.team }}</p><h2 id="player-results-title" ref="heading" tabindex="-1">{{ player.name }}</h2><p class="player-search-summary">已公布出场 {{ results.length }} 场 <span>/</span> {{ replayMatches.length }} 场有回放入口</p></div>
    </div><button type="button" class="back-calendar" @click="emit('back')"><span aria-hidden="true">←</span> 返回日历</button></div>
    <div class="player-results-toolbar"><h3>本赛季比赛与回放</h3><div class="table-filters" role="group" aria-label="筛选选手比赛"><button type="button" :class="{ active: !onlyReplays }" :aria-pressed="!onlyReplays" @click="onlyReplays = false">全部场次 {{ results.length }}</button><button type="button" :class="{ active: onlyReplays }" :aria-pressed="onlyReplays" @click="onlyReplays = true">有回放 {{ replayMatches.length }}</button></div></div>
    <p class="player-search-note">仅按已公布的出场选手匹配，不将战队参赛推断为个人出场。桌级或双屏分段按比赛日列出，某一段可能没有这位选手的对局，也可能只含部分对局。</p>
    <div v-if="!filtered.length" class="empty-state"><span class="empty-tile" aria-hidden="true">發</span><h3>{{ onlyReplays ? '暂未取得这位选手的回放' : '暂未查到已公布的出场记录' }}</h3><p>缺失的回放会随赛季数据更新补齐，也可以返回日历继续查找。</p></div>
    <ol v-else class="player-match-list">
      <li v-for="row in visible" :key="row.match.id" class="player-match-result">
        <div class="result-date"><time :datetime="row.match.date">{{ row.match.date.slice(5).replace('-', '.') }}</time><span>{{ formatDate(row.match.date, { weekday: 'short' }) }}</span><small>{{ row.match.date.slice(0, 4) }}</small></div>
        <div class="result-detail"><div class="result-match-heading"><h4>{{ row.match.table }} 桌 · 第{{ row.match.round === 1 ? '一' : '二' }}场</h4><span>{{ row.match.table === 'A' ? '白桌' : '黑桌' }}</span></div><ul class="result-lineup" aria-label="本场出场选手"><li v-for="opponent in row.match.players" :key="opponent.team_id" :class="{ 'selected-lineup-player': playerKey(opponent) === playerKey(player) }"><strong>{{ opponent.name && opponent.id ? opponent.name : '选手待公布' }}</strong><span>{{ opponent.team }}</span></li></ul>
          <div class="result-replay-groups"><div v-for="commentator in commentators" :key="commentator.name" class="result-replay-group"><span>{{ commentator.name }}</span><template v-if="row.replays.some(r => r.author === commentator.name)"><a v-for="(resource, index) in row.replays.filter(r => r.author === commentator.name)" :key="resource.id" :href="resource.url" target="_blank" rel="noopener noreferrer" :aria-label="`${row.match.date} ${row.match.table}桌第${row.match.round}场 ${commentator.name}回放${index + 1}，新窗口打开斗鱼`">{{ resource.granularity === 'match' ? '单场回放' : resource.granularity === 'event_session' ? '回放分段' : '桌级分段' }}<span v-if="row.replays.filter(r => r.author === commentator.name).length > 1">{{ String(index + 1).padStart(2, '0') }}</span><small v-if="resource.uncertainOrder">顺序待核</small><small v-if="resource.granularity === 'event_session'">未分桌 / 双屏</small><span aria-hidden="true">↗</span></a></template><span v-else class="replay-unavailable" aria-disabled="true">暂无回放</span></div></div>
        </div>
      </li>
    </ol>
    <div v-if="visible.length < filtered.length" class="load-player-matches"><button type="button" @click="visibleCount += 12">加载更多比赛 <span>还有 {{ filtered.length - visible.length }} 场</span></button></div>
  </section>
</template>
