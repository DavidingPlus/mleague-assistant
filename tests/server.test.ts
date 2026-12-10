import assert from 'node:assert/strict'
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import { createApp, startServer } from '../scripts/server.mjs'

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
