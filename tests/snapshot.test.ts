import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { fetchSnapshot } from '../src/snapshot.ts'

const raw = () => JSON.parse(readFileSync(new URL('../scripts/samples/viewing-2026-12-08-season.json', import.meta.url), 'utf8'))

test('viewing data is loaded from the site base path with timeout, size and schema checks', async () => {
  for (const base of ['./', '/', '/assistant/']) {
    let requests = 0
    const transport: typeof fetch = async (url, options) => {
      requests++
      assert.equal(url, `${base}api/viewing`)
      assert.equal(options?.cache, 'no-store')
      assert.ok(options?.signal instanceof AbortSignal)
      return new Response(JSON.stringify(raw()))
    }
    const data = await fetchSnapshot(base, transport)
    assert.equal(requests, 1)
    assert.equal(data.matches.length, 300)
    assert.ok(data.resources.every(r => r.author !== '立直猫头鹰'))
  }
})

test('configured data endpoint is independent of the static deployment', async () => {
  const endpoint = '/api/viewing'
  const result = await fetchSnapshot('/', async url => {
    assert.equal(url, endpoint)
    return new Response(JSON.stringify(raw()))
  }, endpoint)
  assert.equal(result.matches.length, 300)
})

test('reloading uses the served snapshot even when the deployed version is rolled back', async () => {
  const current = raw()
  const older = raw()
  older.season.name = 'Previous deployed snapshot'
  const snapshots = [current, older]
  const transport: typeof fetch = async url => {
    assert.equal(url, './api/viewing')
    return new Response(JSON.stringify(snapshots.shift()))
  }
  assert.equal((await fetchSnapshot('./', transport)).season?.name, current.season.name)
  assert.equal((await fetchSnapshot('./', transport)).season?.name, older.season.name)
  assert.equal(snapshots.length, 0)
})

test('failed, malformed or oversized site responses are rejected without fallback requests', async () => {
  const invalid = raw()
  invalid.collection.status = 'failed'
  for (const response of [
    new Response('upstream failed', { status: 503 }),
    new Response('<html>error</html>'),
    new Response(JSON.stringify(invalid)),
    new Response('{}', { headers: { 'content-length': '6000000' } }),
    new Response(' '.repeat(5 * 1024 * 1024 + 1)),
  ]) {
    let requests = 0
    await assert.rejects(fetchSnapshot('./', async () => { requests++; return response }))
    assert.equal(requests, 1)
  }
  await assert.rejects(fetchSnapshot('./', async () => { throw new TypeError('Network unavailable') }))
})
