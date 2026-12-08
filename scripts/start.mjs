import { spawn } from 'node:child_process'
import { existsSync } from 'node:fs'
import http from 'node:http'
import net from 'node:net'
import { fileURLToPath } from 'node:url'
import path from 'node:path'

const root = fileURLToPath(new URL('../', import.meta.url))
const vite = path.join(root, 'node_modules/vite/bin/vite.js')
const [major, minor] = process.versions.node.split('.').map(Number)
if (major < 22 || (major === 22 && minor < 12)) throw new Error('Node.js 22.12 or newer is required.')
if (!existsSync(vite)) throw new Error('Dependencies are missing. Run npm.cmd install in the project folder.')
if (process.argv.includes('--check')) {
  console.log(`Start checks passed\nNode: ${process.version}\nProject: ${root}`)
  process.exit(0)
}

function ourServer(port) {
  return new Promise(resolve => {
    const request = http.get(`http://127.0.0.1:${port}/`, { timeout: 500 }, response => {
      let body = ''
      response.on('data', chunk => { body += chunk })
      response.on('end', () => resolve(response.statusCode === 200 && body.includes('content="mleague-assistant"')))
    })
    request.on('timeout', () => request.destroy())
    request.on('error', () => resolve(false))
  })
}
function freePort(port) {
  return new Promise((resolve, reject) => {
    const server = net.createServer()
    server.once('error', error => error.code === 'EADDRINUSE' ? resolve(false) : reject(error))
    server.listen(port, '127.0.0.1', () => server.close(() => resolve(true)))
  })
}
function openBrowser(url) {
  if (process.argv.includes('--no-open')) return
  const command = process.platform === 'win32' ? ['cmd.exe', ['/d', '/c', 'start', '', url]] :
    process.platform === 'darwin' ? ['open', [url]] : ['xdg-open', [url]]
  const child = spawn(command[0], command[1], { windowsHide: true, stdio: 'ignore' })
  child.on('error', () => console.log(`Open this URL in your browser: ${url}`))
}

let selectedPort
for (let port = 5173; port <= 5193; port++) {
  const url = `http://127.0.0.1:${port}/`
  if (await ourServer(port)) {
    console.log(`Website is already running: ${url}`)
    openBrowser(url)
    process.exit(0)
  }
  if (await freePort(port)) { selectedPort = port; break }
}
if (!selectedPort) throw new Error('Ports 5173-5193 are busy. Close an old preview server and try again.')
const url = `http://127.0.0.1:${selectedPort}/`
const server = spawn(process.execPath, [vite, '--host', '127.0.0.1', '--port', String(selectedPort), '--strictPort'], {
  cwd: root, stdio: 'inherit', env: { ...process.env, BROWSER: 'none' }, windowsHide: true,
})
let opened = false
const ready = setInterval(async () => {
  if (await ourServer(selectedPort) && !opened) {
    opened = true
    clearInterval(ready)
    clearTimeout(deadline)
    console.log(`Website ready: ${url}\nKeep this window open. Press Ctrl+C to stop.`)
    openBrowser(url)
  }
}, 300)
const deadline = setTimeout(() => {
  clearInterval(ready)
  console.error('The preview server did not become ready within 30 seconds.')
  server.kill()
  process.exitCode = 1
}, 30_000)
server.on('error', error => { clearInterval(ready); clearTimeout(deadline); console.error(error.message); process.exitCode = 1 })
server.on('exit', code => { clearInterval(ready); clearTimeout(deadline); process.exitCode ||= code ?? 0 })
process.on('SIGINT', () => server.kill())
process.on('SIGTERM', () => server.kill())
