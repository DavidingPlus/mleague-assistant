import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { createLiveStatusMiddleware } from './scripts/live-status.ts'

export default defineConfig({
  plugins: [vue(), {
    name: 'douyu-live-status',
    configureServer(server) { server.middlewares.use(createLiveStatusMiddleware()) },
    configurePreviewServer(server) { server.middlewares.use(createLiveStatusMiddleware()) },
  }],
  base: './',
})
