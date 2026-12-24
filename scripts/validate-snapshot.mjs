import { readFile } from 'node:fs/promises'
import { parseViewing } from '../src/data.ts'
import { MAX_BYTES } from '../src/snapshot.ts'

const bytes = await readFile(process.argv[2])
if (bytes.length > MAX_BYTES) throw new Error('Snapshot exceeds browser limit')
const input = JSON.parse(bytes, (key, value) => {
  if (['title', 'room_name', 'rank', 'point', 'score', 'cookie', 'raw'].includes(key.toLowerCase())) {
    throw new Error('Unsafe field in public snapshot')
  }
  return value
})
const viewing = parseViewing(input)
if (viewing.resources.length !== input.resources.length) throw new Error('Unrecognized commentator')
