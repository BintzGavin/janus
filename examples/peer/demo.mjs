// Disposable example only. All roles share this test process and account.
import {mkdtempSync,rmSync,writeFileSync} from 'node:fs'
import {execFileSync} from 'node:child_process'
import {createInterface} from 'node:readline/promises'
import {pathToFileURL,fileURLToPath} from 'node:url'
import {resolve} from 'node:path'
import {fixtures} from './demo_id.mjs'
import {choices,donation} from './pickup.mjs'
const home=pathToFileURL(resolve(process.argv[2]||'local/current')+'/')
const {bindJson}=await import(new URL('janus.mjs',home))
const {serve,connect}=await import(new URL('peer/loop.mjs',home))
const data=mkdtempSync('/tmp/j13-demo-'), file=data+'/pickup.json'
let ui
let app,endpoint
async function run(){
  execFileSync('python3',['-IBS',fileURLToPath(new URL('test_certs.py',import.meta.url)),data+'/test'])
  const id=fixtures(data+'/test')
  writeFileSync(file,JSON.stringify({revision:3,boxes:10,trip:null}),{flag:'wx',mode:0o600})
  app=await bindJson(file,donation,{contract:'pickup/1',create:true})
  const owner=app.owner
  endpoint=await serve(app,id.identity('server'),id.enrollment)
  console.log('Temporary listener',endpoint.address,endpoint.port)
  const open=role=>connect(endpoint.port,owner,id.identity(role),id.cert('server'))
  const planner=await open('planner')
  const show=r=>console.table(r.quotes.map((q,i)=>({...choices[i],...q})))
  show(await planner.review(choices,'cents','min'))
  console.log('Five more boxes arrived. The smallest van no longer fits.')
  await app.update(data=>{data.revision++;data.boxes+=5})
  const current=await planner.resume()
  show(current)
  await planner.close()
  ui=createInterface({input:process.stdin,output:process.stdout})
  const pick=await ui.question('Choose 1 or 2 to approve, or Enter to stop. ')
  if(!/^[12]$/.test(pick))return
  const decider=await open('decider')
  const request={owner,id:current.id,index:+pick,action:'adopt',key:'pickup-13'}
  writeFileSync(data+'/intent',JSON.stringify(request),{flush:true,flag:'wx',mode:0o600})
  await decider.approveKeyed(request.id,request.index,request.key)
  await decider.close()
  const observer=await open('observer')
  const event=await observer.recover(request.id,'adopt',request.key)
  console.log('Observer confirmed',event.id,event.state)
  await observer.close()
}
try{await run()}finally{
  ui?.close();await endpoint?.close();app?.close()
  rmSync(data,{recursive:true,force:true})
}
