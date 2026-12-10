import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { createLiveStatusMiddleware } from './scripts/live-status.ts'
import { createDataMiddleware, startCollection } from './scripts/data-service.ts'

export default defineConfig({
  plugins: [vue(), {
    name: 'douyu-live-status',
    configureServer(server) {
      server.middlewares.use(createLiveStatusMiddleware())
      server.middlewares.use(createDataMiddleware())
      server.httpServer?.once('listening', () => startCollection())
    },
    configurePreviewServer(server) {
      server.middlewares.use(createLiveStatusMiddleware())
      server.middlewares.use(createDataMiddleware())
      server.httpServer.once('listening', () => startCollection())
    },
  }],
  base: './',
})
