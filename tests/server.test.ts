import assert from 'node:assert/strict'
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import { createApp, startServer } from '../scripts/server.mjs'
import { isCollectionTime, startCollectionSchedule } from '../scripts/data-service.ts'

test('collection schedule follows Beijing time including midnight and daily run', () => {
  const cases: [string, boolean][] = [
    ['2026-12-07T05:50:00Z', false], ['2026-12-07T06:00:00Z', true],
    ['2026-12-07T15:50:00Z', true], ['2026-12-07T16:50:00Z', true],
    ['2026-12-07T17:00:00Z', false], ['2026-12-08T06:03:00Z', false],
    ['2026-12-09T06:00:00Z', false], ['2026-12-09T02:00:00Z', true],
    ['2026-12-09T02:13:00Z', false], ['2026-12-10T06:00:00Z', true],
    ['2026-12-11T16:50:00Z', true], ['2026-12-12T16:00:00Z', false],
  ]
  for (const [date, expected] of cases) assert.equal(isCollectionTime(new Date(date)), expected, date)
})

test('scheduler runs at the scheduled minute and stops when closed', t => {
  t.mock.timers.enable({ apis: ['Date', 'setTimeout'], now: new Date('2026-12-07T05:59:30Z') })
  const calls: (string | undefined)[] = []
  const stop = startCollectionSchedule('data', path => { calls.push(path); return undefined })
  t.mock.timers.tick(30_000)
  assert.deepEqual(calls, ['data'])
  stop()
  t.mock.timers.tick(10 * 60_000)
  assert.deepEqual(calls, ['data'])
})

test('startup starts collection and reports no data until a snapshot exists', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'mleague-start-'))
  const initial = await readFile(new URL('../scripts/samples/viewing-2026-12-08-season.json', import.meta.url), 'utf8')
  const calls: string[] = []
  const server = await startServer({ dataDir: dir, port: 0, host: '127.0.0.1',
    collect: (path: string) => { calls.push(path) },
  })
  try {
    assert.deepEqual(calls, [dir])
    const address = server.address()
    if (!address || typeof address === 'string') throw new Error('No listening address')
    assert.equal((await fetch(`http://127.0.0.1:${address.port}/api/viewing`)).status, 503)
    await writeFile(join(dir, 'viewing.json'), initial)
    assert.deepEqual(await (await fetch(`http://127.0.0.1:${address.port}/api/viewing`)).json(), JSON.parse(initial))
  } finally {
    await new Promise<void>((resolve, reject) => server.close(error => error ? reject(error) : resolve()))
    await rm(dir, { recursive: true, force: true })
  }
})

test('server reads the current persistent snapshot without rebuilding and serves live status', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'mleague-server-'))
  const initial = await readFile(new URL('../scripts/samples/viewing-2026-12-08-season.json', import.meta.url), 'utf8')
  await writeFile(join(dir, 'viewing.json'), initial)
  const server = createApp({ dataDir: dir, fetcher: async () => Response.json({ room: { room_id: 202437, show_status: 2 } }) })
  await new Promise<void>(resolve => server.listen(0, '127.0.0.1', resolve))
  try {
    const address = server.address()
    if (!address || typeof address === 'string') throw new Error('No listening address')
    const base = `http://127.0.0.1:${address.port}`
    assert.equal((await fetch(`${base}/api/viewing`)).status, 200)
    const next = JSON.parse(initial); next.season.name = 'new snapshot'
    await writeFile(join(dir, 'viewing.json'), JSON.stringify(next))
    assert.equal((await (await fetch(`${base}/api/viewing`)).json()).season.name, 'new snapshot')
    assert.equal((await fetch(`${base}/api/viewing`, { method: 'PUT' })).status, 405)
    assert.equal((await (await fetch(`${base}/api/live-status/202437`)).json()).state, 'offline')
    assert.equal((await fetch(`${base}/api/unknown`)).status, 404)
  } finally {
    await new Promise<void>((resolve, reject) => server.close(error => error ? reject(error) : resolve()))
    await rm(dir, { recursive: true, force: true })
  }
})
