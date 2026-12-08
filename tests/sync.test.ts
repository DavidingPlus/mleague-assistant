import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { CACHE_KEY, GITHUB_DATA_URL, cacheSnapshot, fetchSnapshot, isNewerOrEqual, parseSnapshot, readCachedSnapshot } from '../src/sync.ts'

const raw = () => JSON.parse(readFileSync(new URL('../public/viewing.json', import.meta.url), 'utf8'))

test('GitHub download validates the viewing payload and sends a bounded uncached request', async () => {
  const transport: typeof fetch = async (url, options) => {
    assert.equal(url, GITHUB_DATA_URL)
    assert.equal(options?.cache, 'no-store')
    assert.ok(options?.signal instanceof AbortSignal)
    return new Response(JSON.stringify(raw()))
  }
  const snapshot = await fetchSnapshot(GITHUB_DATA_URL, transport)
  assert.equal(snapshot.data.matches.length, 300)
  assert.ok(snapshot.data.resources.every(r => r.author !== '立直猫头鹰'))
})

test('offline cache remains importable across page loads and keeps resource verification fields', () => {
  let saved = ''
  const storage = {
    getItem(key: string) { assert.equal(key, CACHE_KEY); return saved || null },
    setItem(key: string, value: string) { assert.equal(key, CACHE_KEY); saved = value },
  }
  assert.equal(readCachedSnapshot(storage), null)
  const snapshot = parseSnapshot(raw())
  assert.equal(cacheSnapshot(snapshot, storage), true)
  const restored = readCachedSnapshot(storage)
  assert.deepEqual(restored?.data, snapshot.data)
  assert.ok(JSON.parse(saved).resources.every((r: { page_status?: string }) => r.page_status))
  saved = 'broken JSON'
  assert.equal(readCachedSnapshot(storage), null)
  assert.equal(readCachedSnapshot({ getItem() { throw new Error('Storage unavailable') } }), null)
})

test('failed, malformed or oversized GitHub responses are rejected before caching', async () => {
  const invalid = raw()
  invalid.collection.status = 'failed'
  for (const response of [
    new Response('upstream failed', { status: 503 }),
    new Response('<html>error</html>'),
    new Response(JSON.stringify(invalid)),
    new Response('{}', { headers: { 'content-length': '6000000' } }),
    new Response(' '.repeat(5 * 1024 * 1024 + 1)),
  ]) {
    await assert.rejects(fetchSnapshot(GITHUB_DATA_URL, async () => response))
  }
  await assert.rejects(fetchSnapshot(GITHUB_DATA_URL, async () => { throw new TypeError('Network unavailable') }))
})

test('an older GitHub copy cannot replace newer cached data and storage errors keep the current cache', () => {
  const current = parseSnapshot(raw())
  const older = raw()
  older.captured_at = new Date(Date.parse(current.data.captured_at) - 60_000).toISOString()
  const newer = raw()
  newer.captured_at = new Date(Date.parse(current.data.captured_at) + 60_000).toISOString()
  assert.equal(isNewerOrEqual(parseSnapshot(older).data, current.data), false)
  assert.equal(isNewerOrEqual(parseSnapshot(newer).data, current.data), true)
  assert.equal(isNewerOrEqual(current.data, current.data), true)
  assert.equal(isNewerOrEqual(current.data, null), true)
  assert.equal(cacheSnapshot(current, { setItem() { throw new Error('Quota exceeded') } }), false)
})
