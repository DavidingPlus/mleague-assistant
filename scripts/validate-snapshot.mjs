import { readFile } from 'node:fs/promises'
import { parseViewing } from '../src/data.ts'

parseViewing(JSON.parse(await readFile(process.argv[2], 'utf8')))
