import {readFileSync} from 'node:fs'
import {resolve,dirname} from 'node:path'
import {pathToFileURL} from 'node:url'
import {bindJson,listen} from './janus.mjs'
const [action,file,pin]=process.argv.slice(2)
try{
  const s=JSON.parse(readFileSync(file))
  if(s.schema!=='janus.app/1'||s.store!=='json'||!s.app.endsWith('.mjs')||
     !['app-enable','app-serve'].includes(action))throw Error('expected Node JSON app declaration')
  const locate=key=>resolve(dirname(file),s[key])
  const app=await import(pathToFileURL(locate('app')))
  const create=action==='app-enable'
  if(process.argv.length!==(create?4:5)||!s.socket||!s.file)throw Error('expected app-enable SPEC or app-serve SPEC OWNER')
  const provider=await bindJson(locate('file'),app,{contract:s.contract,clock:s.clock,gate:s.gate,create})
  const target={schema:'janus.target/1',owner:provider.owner,socket:locate('socket')}
  if(create){console.log(JSON.stringify(target));provider.close()}
  else{
    if(provider.owner!==pin)throw Error('different service owner')
    const server=await listen(target.socket,provider)
    async function stop(){await server.close();provider.close()}
    process.once('SIGINT',stop)
    process.once('SIGTERM',stop)
    console.log(JSON.stringify(target))
  }
}catch(e){console.error(e.message);process.exitCode=1}
