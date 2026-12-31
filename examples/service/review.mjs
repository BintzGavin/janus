// Separate JS application. No SQLite file path, copied rules or owner code.
import {readFileSync} from 'node:fs'
import {pathToFileURL} from 'node:url'
import {resolve} from 'node:path'
const [kit,socket,owner,op,...args]=process.argv.slice(2)
const {attach}=await import(pathToFileURL(resolve(kit,'janus.mjs')))
const c=await attach(socket,owner)
try{
  if(op==='review')args[0]=JSON.parse(readFileSync(args[0]))
  if(op==='approve')args[1]=Number(args[1])
  console.log(JSON.stringify(await c[op](...args)))
}finally{await c.close()}
