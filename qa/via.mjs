import {pathToFileURL} from 'node:url'
import {resolve} from 'node:path'
const clientPath=kit=>pathToFileURL(resolve(kit,'janus.mjs'))
const [sdk,target,op,...args]=process.argv.slice(2)
const {client}=await import(clientPath(sdk))
const c=await client(target)
try{
  if(op==='approve'||op==='approveKeyed')args[1]=Number(args[1])
  if(op==='review')args[0]=JSON.parse(args[0])
  console.log(JSON.stringify(await c[op](...args)))
}finally{await c.close()}
