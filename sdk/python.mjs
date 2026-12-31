// Preserve synchronous methods on the JS API. Each foreign call uses a fresh Python session.
import {createInterface} from 'node:readline'
import {spawn,spawnSync} from 'node:child_process'
import {fileURLToPath} from 'node:url'
import {DatabaseSync} from 'node:sqlite'
import {join} from 'node:path'
import {hash,check,raw} from './jh1.mjs'
import {read} from './store.mjs'
const cli=fileURLToPath(new URL('./janus.py',import.meta.url))
function invoke(args,input=''){
  const p=spawnSync('python3',['-BS',cli,...args],{encoding:'utf8',input,maxBuffer:32*1024*1024})
  if(p.error||p.status!==0)throw Error((p.stderr||'reply unavailable').trim()+'; inspect original project before writing again')
  return p.stdout.trim().split('\n').map(x=>JSON.parse(x))
}
export function register(project,spec,seed){
  check(typeof spec==='string','pass a Python spec file')
  return invoke(['register',project,spec,seed])[0]
}
export function migrate(project,adapter){return invoke(['migrate',project,adapter])[0]}
export function pythonProject(work){
  const ident=read(join(work,'identity.json'))
  if(ident.runtime==='python')return true
  if(ident.spec.store!=='sqlite')return false
  const db=new DatabaseSync(join(work,'app.db'),{readOnly:true})
  try{return db.prepare('SELECT binding FROM janus_binding').get()?.binding!==hash(ident)}
  finally{db.close()}
}
export function remote(work,protocol,version){
  const {owner}=read(join(work,'identity.json'))
  let closed=false,seq=0
  function request(op,...args){
    check(!closed,'session closed')
    const q={op,args,seq:++seq,protocol,owner}
    const [g,r]=invoke(['serve',work],raw(q)+'\n')
    check(g?.protocol===protocol&&g.version===version&&g.owner===owner&&r?.seq===seq&&r.owner===owner&&r.protocol===protocol,'unexpected response, inspect project')
    if(Object.hasOwn(r,'error'))throw Error(r.error)
    return r.result
  }
  return methods(owner,protocol,version,request,()=>{closed=true})
}
function methods(owner,protocol,version,request,close){
  return Object.freeze({owner,protocol,version,close,
    state:()=>request('state'),history:()=>request('history'),inspect:id=>request('inspect',id),
    review:(xs,metric,order='max')=>request('review',xs,metric,order),
    approveKeyed:(...args)=>request('approveKeyed',...args),undoKeyed:(...args)=>request('undoKeyed',...args),
    approve:(id,i)=>request('approve',id,i),resume:()=>request('resume'),undo:id=>request('undo',id),
    exportReview:(id,path)=>request('exportReview',id,path)})
}

export function importRecheck(source,dest,spec){return invoke(['import-recheck',source,dest,spec])[0]}

// One serial process per explicitly opened client. No reconnect or replay.
export async function persistent(work,protocol,version){
  const {owner}=read(join(work,'identity.json'))
  const proc=spawn('python3',['-BS',cli,'serve',work],{stdio:['pipe','pipe','inherit']})
  const lines=createInterface({input:proc.stdout,crlfDelay:Infinity})[Symbol.asyncIterator]()
  let seq=0,busy=false,closed=false
  const ended=new Promise(resolve=>proc.once('close',resolve))
  const stop=()=>{closed=true;proc.stdin.end()}
  proc.on('error',stop)
  proc.stdin.on('error',stop)
  async function receive(){
    try{
      const line=await lines.next()
      if(!line.done){
        const r=JSON.parse(line.value)
        if(r.owner===owner&&r.protocol===protocol&&
           (seq===0?r.version===version:r.seq===seq&&(Object.hasOwn(r,'result')!==Object.hasOwn(r,'error'))))return r
      }
    }catch{}
    stop()
    throw Object.assign(Error('session ended or reply invalid; reopen and inspect original project before writing again'),{code:'JANUS_REPLY_UNAVAILABLE'})
  }
  await receive()
  async function request(op,...args){
    check(!busy,'session busy')
    check(!closed,'session closed')
    busy=true
    try{
      const message=raw({op,args,seq:++seq,protocol,owner})+'\n'
      proc.stdin.write(message)
      const r=await receive()
      if(Object.hasOwn(r,'error'))throw Error(r.error)
      return r.result
    }finally{busy=false}
  }
  return methods(owner,protocol,version,request,async()=>{stop();await ended})
}
