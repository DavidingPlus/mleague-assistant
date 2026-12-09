import assert from 'node:assert/strict'
import { once } from 'node:events'
import { createServer } from 'node:http'
import test from 'node:test'
import { fetchRoomStatus, parseRoomStatus } from '../src/live.ts'
import { createLiveStatusMiddleware } from '../scripts/live-status.ts'

test('room state distinguishes live, offline and video loops and rejects unidentified responses', () => {
  for (const [show_status, videoLoop, expected] of [[1, 0, 'live'], [1, 1, 'loop'], [2, 0, 'offline']] as const) {
    assert.equal(parseRoomStatus({ room: { room_id: 202437, show_status, videoLoop } }, '202437'), expected)
  }
  for (const room of [null, {}, { room_id: 999, show_status: 1, videoLoop: 0 },
    { room_id: 202437, show_status: 3, videoLoop: 0 }, { room_id: 202437, show_status: 1 }]) {
    assert.throws(() => parseRoomStatus({ room }, '202437'))
  }
})

test('frontend treats unavailable, malformed or mismatched status responses as unknown', async () => {
  for (const response of [new Response('blocked', { status: 429 }), new Response('<html>offline</html>'),
    Response.json({ roomId: 'other', state: 'live', checkedAt: new Date().toISOString() }),
    Response.json({ roomId: '202437', state: 'offline', checkedAt: 'invalid' })]) {
    assert.deepEqual(await fetchRoomStatus('202437', '/', async () => response), {
      roomId: '202437', state: 'unknown', checkedAt: null,
    })
  }
  assert.equal((await fetchRoomStatus('202437', '/', async () => { throw new Error('Network unavailable') })).state, 'unknown')
})

test('same-origin relay queries only configured rooms, strips upstream content and isolates room failures', async t => {
  const requested: string[] = []
  const relay = createLiveStatusMiddleware(async (input, options) => {
    const url = String(input)
    requested.push(url)
    assert.equal(options?.cache, 'no-store')
    assert.equal(options?.redirect, 'error')
    assert.ok(options?.signal instanceof AbortSignal)
    const id = url.split('/').at(-1)!
    if (id === '2967459') return new Response('blocked', { status: 429 })
    return Response.json({ room: { room_id: Number(id), show_status: id === '202437' ? 1 : 2, videoLoop: 0, room_name: 'SECRET_RESULT' } })
  })
  const server = createServer((request, response) => {
    void relay(request, response, () => { response.writeHead(404).end() })
  })
  server.listen(0, '127.0.0.1')
  await once(server, 'listening')
  t.after(() => new Promise<void>((resolve, reject) => server.close(error => error ? reject(error) : resolve())))
  const address = server.address()
  assert.ok(address && typeof address !== 'string')
  const base = `http://127.0.0.1:${address.port}/`
  const states = await Promise.all(['202437', '12659282', '2967459'].map(id => fetchRoomStatus(id, base)))
  assert.deepEqual(states.map(r => r.state), ['live', 'offline', 'unknown'])
  assert.equal(requested.length, 3)
  assert.ok(requested.every(url => /^https:\/\/www\.douyu\.com\/betard\/(202437|12659282|2967459)$/.test(url)))
  const response = await fetch(`${base}api/live-status/202437`)
  assert.equal(response.headers.get('cache-control'), 'no-store')
  assert.deepEqual(Object.keys(await response.json()).sort(), ['checkedAt', 'roomId', 'state'])
  const count = requested.length
  assert.equal((await fetch(`${base}api/live-status/999`)).status, 404)
  assert.equal((await fetch(`${base}api/live-status/202437`, { method: 'POST' })).status, 405)
  assert.equal(requested.length, count)
})
