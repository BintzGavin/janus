import {open,driver} from './compose/compose.mjs'
import {credit,seed} from './compose/remit/ledger.mjs'
import {digest} from '../sdk/compose_engine.mjs'
import fs from 'node:fs'
import {fileURLToPath} from 'node:url'
const here=fileURLToPath(new URL('.',import.meta.url))
const example=join(here,'compose','remit')
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {spawnSync} from 'node:child_process'
import assert from 'node:assert/strict'
const d=driver(process.env.CLASSIC_LEVEL)
const folder=()=>fs.mkdtempSync(join(tmpdir(),'ks-'))
function connection(dir){return new d.ClassicLevel(dir+'/ledger',{valueEncoding:'json'})}
function data(db){return db.iterator({gte:'a',lt:'z~'}).all()}
async function isolation(backend,mode){
  const root=folder(),db=connection(root)
  fs.cpSync(example,root+'/remit',{recursive:true})
  const opts={driver:d,backend,manifest:root+'/remit/plan.json'}
  await db.open();await seed(db,7,1000)
  const s=await open(db,{...opts,create:true})
  const original=await s.compare({mode})
  async function during(rev){
    assert.equal(rev,40)
    await s.update(credit)
    assert.equal(db.getSync('revision'),41)
    assert.equal(db.getSync('due/invoice-0-0').due,0)
  }
  const stamp=await s.compare({mode,record:false,afterSnapshot:during})
  assert.equal(stamp.pin,original.pin)
  assert.equal(stamp.revision,40)
  const old=stamp.bundle.before.find(row=>row[0]==='due/invoice-0-0')[1].due
  assert(old>0)
  await assert.rejects(s.approve(original.id,original.winner,'stale'),/changed|stale/)
  const advanced=await s.compare({mode,reuse:original.id})
  assert.notEqual(original.pin,advanced.pin)
  assert.deepEqual(advanced.reused,[])
  const policy=root+'/remit/oldest.mjs'
  fs.writeFileSync(policy,fs.readFileSync(policy,'utf8').replace('b.days-a.days','a.days-b.days'))
  const edited=await s.compare({mode,reuse:advanced.id})
  const fresh=await s.compare({mode,record:false})
  assert.equal(edited.pin,fresh.pin)
  assert.equal(edited.reused.length,5)
  assert.notEqual(edited.pin,advanced.pin)
  assert.equal(await s.replay(original.id),original.pin)
  const before=await data(db)
  const event=await s.approve(edited.id,edited.winner,'select')
  const undone=await s.undo(edited.id,'restore','select')
  assert.equal(undone.parent,event.id)
  const after=await data(db)
  assert.deepEqual(after,before.map(([k,v])=>[k,k==='revision'?43:v]))
  assert.equal(db.getSync('memo/credit-47'),'account credit')
  await assert.rejects(s.compare({mode,afterSnapshot:async()=>s.update(()=>[{type:'put',key:'memo/note',value:7}])}),/stale/)
  assert.equal((await s.history()).length,3)
  assert.equal(db.getSync('revision'),44)
  const latest=await s.compare({mode})
  await s.approve(latest.id,latest.winner,'final')
  await s.update(()=>[{type:'put',key:'memo/next',value:1}])
  await assert.rejects(s.undo(latest.id,'cancel','final'),/later/)
  assert.equal(db.getSync('memo/next'),1)
  await s.close();await db.close()
  fs.rmSync(root,{recursive:true})
  return {backend,mode,original:original.pin,oldPinned:stamp.pin,pinnedDue:old,liveDue:0,newPin:advanced.pin,
    changedQuoteIndexes:edited.quotes.flatMap((q,i)=>digest(q)===digest(advanced.quotes[i])?[]:[i]),
    revision:advanced.revision,editReused:edited.reused,revisionReused:advanced.reused,heldStaleReview:true,heldStaleApproval:true,
    heldLateUndo:true,restored:after.length,creditRetained:true}
}
async function interrupted(backend){
  const root=folder(),db=connection(root)
  const cfg={backend,manifest:join(example,'plan.json'),driver:d}
  await db.open();await seed(db)
  const s=await open(db,{...cfg,create:true})
  const r=await s.compare()
  const owner=s.owner
  const before=await data(db)
  await s.close();await db.close()
  const p=spawnSync(process.execPath,[fileURLToPath(import.meta.url),'cut',root,backend,owner,r.id,String(r.winner)])
  assert.equal(p.status,81,p.stderr.toString())
  assert.equal(p.stdout.length,0)
  const fresh=connection(root)
  await fresh.open()
  await assert.rejects(open(fresh,{...cfg,owner:'another-owner'}),/owner/)
  const q=await open(fresh,{...cfg,owner})
  const event=await q.recover(r.id,'adopt','issue')
  assert.equal(event.state.revision,41)
  assert.equal(event.input.pin,r.pin)
  assert.equal((await q.history()).length,1)
  await assert.rejects(q.recover(r.id,'adopt','wrong'),/matching/)
  const inverse=await q.undo(r.id,'withdraw','issue')
  assert.deepEqual(await data(fresh),before.map(([k,v])=>[k,k==='revision'?42:v]))
  assert.equal(inverse.parent,event.id)
  assert.deepEqual(await q.recover(r.id,'adopt','issue'),event)
  await q.close();await fresh.close()
  fs.rmSync(root,{recursive:true})
  return {backend,exit:p.status,replyBytes:p.stdout.length,owner,review:r.id,event,inverse}
}
if(process.argv[2]==='cut'){
  const [root,backend,owner,id,index]=process.argv.slice(3)
  const db=connection(root)
  await db.open()
  const s=await open(db,{backend,owner,manifest:join(example,'plan.json'),driver:d})
  // Terminate only after the actual synchronized batch resolves, before notifying the caller.
  const batch=db.batch.bind(db)
  db.batch=async(ops,options)=>{
    await batch(ops,options)
    if(options.sync&&ops.some(x=>x.key==='revision'&&x.value===41))process.exit(81)
  }
  await s.approve(id,+index,'issue')
  throw Error('missed cut')
}
const isolationChecks=[],cuts=[]
for(const b of ['janus']){
  for(const mode of ['lazy','prefix']){
    const c=await isolation(b,mode)
    isolationChecks.push(c)
    console.log(b,mode,c.pinnedDue,c.liveDue,c.changedQuoteIndexes)
  }
  cuts.push(await interrupted(b))
}
assert.equal(new Set(isolationChecks.map(x=>x.original)).size,1)
assert.equal(new Set(isolationChecks.map(x=>x.newPin)).size,1)
console.log(JSON.stringify({isolation: isolationChecks.length, interrupted: cuts.length, passed:true}))
