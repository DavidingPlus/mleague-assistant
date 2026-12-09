import { handleLiveStatusRequest } from '../../../scripts/live-status-handler.ts'

export function onRequest(context: { request: Request; params: { roomId: string } }): Promise<Response> {
  return handleLiveStatusRequest(context.params.roomId, context.request.method)
}
