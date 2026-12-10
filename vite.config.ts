import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { createLiveStatusMiddleware } from './scripts/live-status.ts'
import { createDataMiddleware, startCollection, startCollectionSchedule } from './scripts/data-service.ts'

function startDataService(server: import('node:events').EventEmitter) {
  startCollection()
  const stopSchedule = startCollectionSchedule(undefined)
  server.once('close', stopSchedule)
}

export default defineConfig({
  plugins: [vue(), {
    name: 'douyu-live-status',
    configureServer(server) {
      server.middlewares.use(createLiveStatusMiddleware())
      server.middlewares.use(createDataMiddleware())
      server.httpServer?.once('listening', () => startDataService(server.httpServer!))
    },
    configurePreviewServer(server) {
      server.middlewares.use(createLiveStatusMiddleware())
      server.middlewares.use(createDataMiddleware())
      server.httpServer.once('listening', () => startDataService(server.httpServer))
    },
  }],
  base: './',
})
