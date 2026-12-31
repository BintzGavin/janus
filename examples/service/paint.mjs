// The mix room owns its live palette. Only this process can supply stock updates.
import {readFileSync} from 'node:fs'
import {createInterface} from 'node:readline'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import * as paint from '../paint/app.mjs'
const [kit,path]=process.argv.slice(2)
const {listen,memoryProvider}=await import(pathToFileURL(resolve(kit,'janus.mjs')))
const initial=JSON.parse(readFileSync(new URL('../paint/seed.json',import.meta.url)))
const provider=memoryProvider(initial,paint,{clock:'edition'})
const server=await listen(path,provider)
console.log(JSON.stringify({owner:provider.owner,socket:path}))
const input=createInterface({input:process.stdin})
process.on('SIGTERM',()=>input.close())
for await(const line of input){
  if(line==='close')break
  const {color,grams}=JSON.parse(line)
  const current=provider.update(draft=>{
    if(!Number.isSafeInteger(grams)||grams<0)throw Error('invalid count')
    draft.palette.find(r=>r.color===color).grams=grams
    draft.edition++
  })
  console.log(JSON.stringify({edition:current.edition}))
}
await server.close()
provider.close()
process.stdin.pause()
