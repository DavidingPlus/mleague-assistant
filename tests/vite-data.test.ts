import assert from 'node:assert/strict'
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import { createServer } from 'vite'

test('Vite serves first-run status and reads the collected snapshot', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'mleague-vite-'))
  const oldData = process.env.DATA_DIR, oldPython = process.env.PYTHON
  process.env.DATA_DIR = dir
  process.env.PYTHON = '__missing_python_for_test__'
  const server = await createServer({ logLevel: 'silent', server: { host: '127.0.0.1', port: 0 } })
  try {
    await server.listen()
    const address = server.httpServer?.address()
    if (!address || typeof address === 'string') throw new Error('No listening address')
    const url = `http://127.0.0.1:${address.port}/api/viewing`
    assert.equal((await fetch(url)).status, 503)
    await writeFile(join(dir, 'viewing.json'), await readFile(new URL('../scripts/samples/viewing-2026-12-08-season.json', import.meta.url)))
    const response = await fetch(url)
    assert.equal(response.status, 200)
    assert.equal((await response.json()).schema, 'douyu-link-probe-1')
  } finally {
    await server.close()
    if (oldData === undefined) delete process.env.DATA_DIR; else process.env.DATA_DIR = oldData
    if (oldPython === undefined) delete process.env.PYTHON; else process.env.PYTHON = oldPython
    await rm(dir, { recursive: true, force: true })
  }
})
