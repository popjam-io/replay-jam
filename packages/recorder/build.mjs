import { build } from 'esbuild'
import { copyFile, readFile } from 'node:fs/promises'

const notice = await readFile('THIRD_PARTY_NOTICES.txt', 'utf8')
const footer = {js: `/*!\n${notice.replaceAll('*/', '* /')}\n*/`}
await build({entryPoints:['src/index.ts'],bundle:true,format:'esm',target:'es2022',outfile:'dist/index.js',sourcemap:true,footer})
await build({entryPoints:['src/script.ts'],bundle:true,format:'iife',target:'es2022',outfile:'dist/recorder.js',minify:true,legalComments:'eof',footer})
await copyFile('THIRD_PARTY_NOTICES.txt', 'dist/THIRD_PARTY_NOTICES.txt')
