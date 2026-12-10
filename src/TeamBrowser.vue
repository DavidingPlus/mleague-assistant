<script setup lang="ts">
import { computed, onUnmounted, ref } from 'vue'
import teams from './teams.json'
import { playerKey, teamRosters } from './players'
import { portraitForPlayer } from './portraits'
import type { Player, ViewingData } from './data'

const props = defineProps<{ data: ViewingData | null; selected: Player | null }>()
const emit = defineEmits<{ select: [player: Player] }>()
const baseUrl = import.meta.env.BASE_URL
const activeTeam = ref<keyof typeof teams | null>(null)
const browser = ref<HTMLElement | null>(null)
const rosters = computed(() => props.data ? teamRosters(props.data) : new Map<string, Player[]>())
const members = computed(() => activeTeam.value ? rosters.value.get(activeTeam.value) ?? [] : [])
const failedPhotos = ref(new Set<string>())
let closeTimer: ReturnType<typeof setTimeout> | undefined

function keepOpen() { clearTimeout(closeTimer) }
function openTeam(slug: keyof typeof teams) { keepOpen(); activeTeam.value = slug }
function closeTeam(restoreFocus = false) {
  keepOpen()
  if (restoreFocus && activeTeam.value) browser.value?.querySelector<HTMLButtonElement>(`[data-team="${activeTeam.value}"]`)?.focus()
  activeTeam.value = null
}
function scheduleClose(ignoreFocus = false) {
  keepOpen()
  closeTimer = setTimeout(() => {
    if (!browser.value?.matches(':hover') && (ignoreFocus || !browser.value?.contains(document.activeElement))) activeTeam.value = null
  }, 180)
}
function onFocusOut(event: FocusEvent) {
  if (!(event.relatedTarget instanceof Node) || !browser.value?.contains(event.relatedTarget)) scheduleClose()
}
function selectPlayer(player: Player) { emit('select', player); closeTeam() }
onUnmounted(keepOpen)
</script>

<template>
  <div ref="browser" class="team-browser" @pointerenter="keepOpen" @pointerleave="event => { if (event.pointerType === 'mouse') scheduleClose(true) }" @focusout="onFocusOut" @keydown.esc.stop.prevent="closeTeam(true)">
    <nav class="team-rail" aria-label="本赛季参赛战队，选择战队查看队员">
      <button v-for="(team, slug) in teams" :key="slug" type="button" :data-team="slug" :class="{ expanded: activeTeam === slug }" :aria-label="`查看${team.name}队员`" :aria-expanded="activeTeam === slug" aria-controls="team-roster" @pointerenter="event => { if (event.pointerType === 'mouse') openTeam(slug) }" @focus="event => { if ((event.target as HTMLElement).matches(':focus-visible')) openTeam(slug) }" @click="openTeam(slug)">
        <img :src="`${baseUrl}${team.image}`" :alt="team.name" width="80" height="52" />
      </button>
    </nav>
    <section v-if="activeTeam" id="team-roster" class="team-roster" :aria-label="`${teams[activeTeam].name}队员`">
      <div class="roster-heading"><div><h2>{{ teams[activeTeam].name }}</h2><p>点击选手，查找本赛季的出场场次与回放</p></div><button class="text-button" type="button" aria-label="收起战队队员" @click="closeTeam(true)">收起 ×</button></div>
      <div v-if="members.length" class="roster-grid">
        <button v-for="player in members" :key="playerKey(player)!" class="roster-player" type="button" :aria-label="`查看${player.name}本赛季比赛与回放`" :aria-pressed="selected ? playerKey(player) === playerKey(selected) : false" @click="selectPlayer(player)">
          <img v-if="portraitForPlayer(player.id) && !failedPhotos.has(player.id!)" :src="`${baseUrl}${portraitForPlayer(player.id)}`" :alt="`${player.name}的照片`" width="96" height="144" @error="failedPhotos.add(player.id!)" />
          <span v-else class="roster-photo-placeholder" aria-hidden="true">M.</span>
          <span class="roster-player-info"><strong>{{ player.name }}</strong><span>本赛季比赛与回放 <span aria-hidden="true">↗</span></span></span>
        </button>
      </div>
      <p v-else class="roster-pending">{{ data ? '当前赛季数据暂未包含该队已公布的选手。' : '赛季数据载入后即可查看队员。' }}</p>
    </section>
  </div>
</template>
