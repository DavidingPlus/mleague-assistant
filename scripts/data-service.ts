import { spawn } from 'node:child_process'
import { readFile } from 'node:fs/promises'
import type { IncomingMessage, ServerResponse } from 'node:http'
import { resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('../', import.meta.url))

export function startCollection(dataDir = process.env.DATA_DIR || resolve(root, 'data'), spawnProcess = spawn) {
  const python = process.env.PYTHON || (process.platform === 'win32' ? 'python' : 'python3')
  try {
    const child = spawnProcess(python, [resolve(root, 'scripts/collect_server.py')], {
      cwd: root, stdio: 'inherit', env: { ...process.env, DATA_DIR: resolve(dataDir) },
    })
    child.on('error', error => console.error('Collection could not start:', error.message))
    child.on('exit', (code, signal) => {
      if (code !== 0) console.error('Collection failed or was skipped:', signal || code)
    })
    return child
  } catch (error) {
    console.error('Collection could not start:', error)
  }
}

export function isCollectionTime(now: Date) {
  const beijing = new Date(now.getTime() + 8 * 60 * 60 * 1000)
  const day = beijing.getUTCDay(), hour = beijing.getUTCHours(), minute = beijing.getUTCMinutes()
  return (hour === 10 && minute === 0) ||
    (minute % 10 === 0 && (([1, 2, 4, 5].includes(day) && hour >= 14) ||
      ([2, 3, 5, 6].includes(day) && hour === 0)))
}

export function startCollectionSchedule(dataDir: string | undefined, collect = startCollection) {
  let timer: ReturnType<typeof setTimeout>
  const schedule = () => {
    const delay = 60_000 - Date.now() % 60_000
    timer = setTimeout(() => {
      if (isCollectionTime(new Date())) {
        console.log('Starting scheduled collection')
        collect(dataDir)
      }
      schedule()
    }, delay)
    timer.unref()
  }
  schedule()
  return () => clearTimeout(timer)
}

export function createDataMiddleware(dataDir = process.env.DATA_DIR || resolve(root, 'data')) {
  return async (request: IncomingMessage, response: ServerResponse, next: () => void) => {
    if ((request.url ?? '').split('?')[0] !== '/api/viewing') { next(); return }
    if (request.method !== 'GET') { response.writeHead(405, { Allow: 'GET', 'Cache-Control': 'no-store' }).end(); return }
    try {
      const data = await readFile(resolve(dataDir, 'viewing.json'))
      response.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' }).end(data)
    } catch (error) {
      const missing = (error as NodeJS.ErrnoException).code === 'ENOENT'
      response.writeHead(missing ? 503 : 500, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' })
        .end(JSON.stringify({ error: missing ? 'data_unavailable' : 'data_read_failed' }))
    }
  }
}
