import type { IncomingMessage, ServerResponse } from 'node:http'
import { handleLiveStatusRequest } from './live-status-handler.ts'

// Browser requests need a same-origin relay: Douyu does not return CORS permission.
export function createLiveStatusMiddleware(fetcher: typeof fetch = fetch) {
  return async (request: IncomingMessage, response: ServerResponse, next: () => void) => {
    const prefix = '/api/live-status/'
    const pathname = (request.url ?? '').split('?')[0]!
    if (!pathname.startsWith(prefix)) { next(); return }
    const roomId = pathname.slice(prefix.length)
    const result = await handleLiveStatusRequest(roomId, request.method ?? '', fetcher)
    result.headers.forEach((value, name) => response.setHeader(name, value))
    response.writeHead(result.status).end(await result.text())
  }
}
