import assert from 'node:assert/strict'
import test from 'node:test'
import { onRequest } from '../edge-functions/api/live-status/[roomId].ts'
import { fetchRoomStatus } from '../src/live.ts'

const context = (roomId: string, method = 'GET') => ({
  request: new Request(`https://example.test/api/live-status/${roomId}`, { method }), params: { roomId },
})

test('EdgeOne handler serves all configured rooms through the existing frontend contract without spoilers', async t => {
  const states = ['live', 'offline', 'loop']
  const ids = ['202437', '12659282', '2967459']
  const requested: string[] = []
  t.mock.method(globalThis, 'fetch', async (input: RequestInfo | URL, options?: RequestInit) => {
    requested.push(String(input))
    const id = String(input).split('/').at(-1)!
    assert.equal(options?.redirect, 'error')
    assert.equal(options?.cache, 'no-store')
    assert.ok(options?.signal instanceof AbortSignal)
    return Response.json({ room: { room_id: Number(id), show_status: id === ids[1] ? 2 : 1,
      videoLoop: id === ids[2] ? 1 : 0, room_name: 'SECRET_RESULT' }, title: 'SECRET_RESULT' })
  })
  for (const [index, id] of ids.entries()) {
    const result = await onRequest(context(id))
    assert.equal(result.status, 200)
    assert.equal(result.headers.get('cache-control'), 'no-store')
    assert.match(result.headers.get('content-type')!, /application\/json/)
    const body = await result.text()
    assert.ok(!body.includes('SECRET_RESULT'))
    assert.deepEqual(Object.keys(JSON.parse(body)).sort(), ['checkedAt', 'roomId', 'state'])
    const status = await fetchRoomStatus(id, '/', async () => new Response(body))
    assert.equal(status.state, states[index])
    assert.ok(Number.isFinite(Date.parse(status.checkedAt!)))
  }
  assert.deepEqual(requested, ids.map(id => `https://www.douyu.com/betard/${id}`))
})

test('EdgeOne rejects unsupported methods and rooms without calling Douyu', async t => {
  const fetcher = t.mock.method(globalThis, 'fetch', async () => { throw new Error('Unexpected upstream request') })
  for (const id of ['999', '202437/extra', 'https://example.test', '']) {
    const result = await onRequest(context(id))
    assert.equal(result.status, 404)
    assert.equal(result.headers.get('cache-control'), 'no-store')
  }
  for (const method of ['POST', 'HEAD', 'OPTIONS']) {
    const result = await onRequest(context('202437', method))
    assert.equal(result.status, 405)
    assert.equal(result.headers.get('allow'), 'GET')
  }
  assert.equal(fetcher.mock.callCount(), 0)
})

test('EdgeOne upstream failures return 502 and the frontend displays unknown', async t => {
  for (const payload of [new Response('blocked', { status: 429 }), new Response('<html>blocked</html>'),
    Response.json({ room: { room_id: 999, show_status: 1, videoLoop: 0 } }),
    Response.json({ room: { room_id: 202437, show_status: 1 } }), null]) {
    const mock = t.mock.method(globalThis, 'fetch', async () => {
      if (!payload) throw new Error('Network failed')
      return payload
    })
    const result = await onRequest(context('202437'))
    assert.equal(result.status, 502)
    assert.equal(result.headers.get('cache-control'), 'no-store')
    const body = await result.text()
    assert.deepEqual(JSON.parse(body), { error: '暂时无法查询直播间状态。' })
    assert.equal((await fetchRoomStatus('202437', '/', async () => new Response(body, { status: 502 }))).state, 'unknown')
    mock.mock.restore()
  }
})

test('EdgeOne aborts slow upstream queries after ten seconds', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  t.mock.method(globalThis, 'fetch', async (_input: RequestInfo | URL, options?: RequestInit) => {
    return new Promise<Response>((_resolve, reject) => {
      options!.signal!.addEventListener('abort', () => reject(new Error('Timed out')), { once: true })
    })
  })
  const pending = onRequest(context('202437'))
  t.mock.timers.tick(10_000)
  assert.equal((await pending).status, 502)
})
