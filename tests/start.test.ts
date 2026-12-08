import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import test from 'node:test'

test('launcher resolves its project from any working directory without pnpm', () => {
  const launcher = fileURLToPath(new URL('../scripts/start.mjs', import.meta.url))
  const output = execFileSync(process.execPath, [launcher, '--check'], { cwd: fileURLToPath(new URL('../public/', import.meta.url)), encoding: 'utf8' })
  assert.match(output, /Start checks passed/)
  assert.match(output, /mleague-assistant/)
})
