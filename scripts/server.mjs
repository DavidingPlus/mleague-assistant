import { createServer } from 'node:http'
import { stat, mkdir } from 'node:fs/promises'
import { createReadStream } from 'node:fs'
import { resolve, sep, extname } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createLiveStatusMiddleware } from './live-status.ts'
import { createDataMiddleware, startCollection, startCollectionSchedule } from './data-service.ts'

const root = fileURLToPath(new URL('../', import.meta.url))
const mime = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8', '.json': 'application/json; charset=utf-8',
  '.png': 'image/png', '.svg': 'image/svg+xml', '.ico': 'image/x-icon'
}

export function createApp({ dataDir = resolve(root, 'data'), staticDir = resolve(root, 'dist'), fetcher = fetch } = {}) {
  const live = createLiveStatusMiddleware(fetcher)
  const data = createDataMiddleware(dataDir)
  const dist = resolve(staticDir)
  return createServer((request, response) => {
    live(request, response, () => data(request, response, async () => {
      try {
        const pathname = decodeURIComponent(new URL(request.url, 'http://localhost').pathname)
        if (pathname.startsWith('/api/')) { response.writeHead(404).end(); return }
        if (!['GET', 'HEAD'].includes(request.method)) { response.writeHead(405, { Allow: 'GET, HEAD' }).end(); return }
        const target = resolve(dist, `.${pathname === '/' ? '/index.html' : pathname}`)
        if (!target.startsWith(dist + sep) || !(await stat(target)).isFile()) { response.writeHead(404).end(); return }
        response.writeHead(200, {
          'Content-Type': mime[extname(target)] || 'application/octet-stream',
          'Cache-Control': /\.[a-zA-Z0-9_-]{8,}\./.test(target) ? 'public, max-age=31536000, immutable' : 'no-cache'
        })
        if (request.method === 'HEAD') response.end()
        else createReadStream(target).on('error', () => response.destroy()).pipe(response)
      } catch (error) {
        response.writeHead(error.code === 'ENOENT' ? 404 : 500, { 'Cache-Control': 'no-store' }).end()
      }
    })).catch(error => { console.error(error); if (!response.headersSent) response.writeHead(500); response.end() })
  })
}

export async function startServer({ dataDir = process.env.DATA_DIR || resolve(root, 'data'),
  port = Number(process.env.PORT || 9178), host = '0.0.0.0', collect = startCollection } = {}) {
  await mkdir(dataDir, { recursive: true })
  const server = createApp({ dataDir })
  await new Promise((resolveListen, reject) => {
    server.once('error', reject)
    server.listen(port, host, () => { server.off('error', reject); resolveListen() })
  })
  console.log('Server listening; starting initial collection')
  collect(dataDir)
  const stopSchedule = startCollectionSchedule(dataDir, collect)
  server.once('close', stopSchedule)
  return server
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  await startServer()
}
