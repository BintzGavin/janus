// Trusted local warehouse storage. Same normalized tables/wire as warehouse.py.
import {DatabaseSync} from 'node:sqlite'
import {isDeepStrictEqual as same} from 'node:util'
import {Writable} from 'node:stream'
import {fileURLToPath} from 'node:url'
import {serveExecutableStorage} from '../../sdk/janus_compose.mjs'
import {check} from '../../sdk/jh1.mjs'

export function openWarehouse(file,{mode='normal'}={}){
  const db=new DatabaseSync(file,{timeout:2000})
  db.exec('PRAGMA synchronous=FULL')
  let published=false
  function snapshot(){
    const revision=db.prepare("SELECT revision FROM warehouses WHERE id='west'").get().revision
    const inventory=db.prepare("SELECT sku,available,reserved FROM bins WHERE warehouse='west' ORDER BY sku COLLATE BINARY").all().map(r=>({...r}))
    const journal=db.prepare("SELECT body FROM journal WHERE resource='west'").get()?.body??null
    return {state:{revision,inventory},journal,...(journal===null?{}:{meta:JSON.parse(journal)})}
  }
  const rollback=()=>{if(db.isTransaction)db.exec('ROLLBACK')}
  // These async callbacks can await application I/O. The demo SQLite driver
  // itself is synchronous; the transaction deliberately has no await points.
  async function read(){
    if(mode==='sleep')await new Promise(r=>setTimeout(r,5000))
    db.exec('BEGIN')
    try{return snapshot()}finally{rollback()}
  }
  async function commit(prior,next){
    db.exec('BEGIN IMMEDIATE')
    try{
      const now=snapshot()
      if(!same(now,prior)){rollback();return false}
      const old=now.state,state=next.state
      if(!same(old,state)){
        check(state.revision===old.revision+1&&same(state.inventory.map(x=>x.sku),old.inventory.map(x=>x.sku)),'unexpected projection mapping')
        for(const x of state.inventory){
          check(db.prepare("UPDATE bins SET available=?,reserved=? WHERE warehouse='west' AND sku=?").run(x.available,x.reserved,x.sku).changes===1,'missing SKU')
          if(mode==='before')throw Error('injected error after uncommitted row update')
        }
        check(db.prepare("UPDATE warehouses SET revision=? WHERE id='west'").run(state.revision).changes===1,'missing warehouse')
      }
      const body=JSON.stringify(next.meta)
      db.prepare("INSERT INTO journal(resource,body) VALUES('west',?) ON CONFLICT(resource) DO UPDATE SET body=excluded.body").run(body)
      check(same(snapshot(),{state,meta:next.meta,journal:body}),'mapper changed state')
      db.exec('COMMIT');published=true
      if(mode==='after')throw Error('injected callback exception after real commit')
      return true
    }catch(error){rollback();throw error}
  }
  return {read,commit,close:()=>db.close(),published:()=>published}
}
if(process.argv[1]&&fileURLToPath(import.meta.url)===process.argv[1]){
  const [file,mode='normal']=process.argv.slice(2),app=openWarehouse(file,{mode})
  // Fault mode for native tests: commit succeeds, only a real prefix is
  // flushed to stdout, then the writable reports failure. Normal mode uses
  // real process.stdout and no wrapper.
  const stdout=mode==='partial'?new Writable({write(chunk,_,done){
    if(!app.published())return process.stdout.write(chunk,done)
    process.stdout.write(chunk.subarray(0,10),error=>done(error??Error('injected short storage reply')))
  }}):process.stdout
  try{await serveExecutableStorage({read:app.read,commit:app.commit,stdout})}
  finally{app.close()}
}
