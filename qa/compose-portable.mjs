import assert from 'node:assert/strict'
import {mkdtempSync,readFileSync,writeFileSync,rmSync,mkdirSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {DatabaseSync} from 'node:sqlite'
import {memorySession,session,sqliteDocumentSession,documentSession} from '../sdk/janus_compose.mjs'
import {digest} from '../sdk/compose_engine.mjs'
import {seed,buildPlan} from '../examples/repair-queue/compare.mjs'

const clone=structuredClone
const dir=mkdtempSync(join(tmpdir(),'portable-repair-'))
const sources=join(dir,'sources')
const shape=s=>s&&Object.keys(s).sort().join()==='revision,technician,work'&&
    Number.isSafeInteger(s.revision)&&typeof s.technician==='string'&&
    s.work&&Object.keys(s.work).sort().join()==='remaining,scheduled'&&
    Array.isArray(s.work.remaining)&&Array.isArray(s.work.scheduled)&&
    [...s.work.remaining,...s.work.scheduled].every(j=>j&&typeof j.id==='string'&&
      Number.isSafeInteger(j.minutes)&&j.minutes>0&&Number.isSafeInteger(j.priority)&&
      ['east','west','north'].includes(j.zone))
const compatible=(old,next)=>shape(old)&&shape(next)&&new Set([...next.work.remaining,...next.work.scheduled].map(x=>x.id)).size===next.work.remaining.length+next.work.scheduled.length
// Independent hand-computed outcomes for two actual repair populations.
// Original urgent then short: C, G; short then urgent: G, C.
// Recipient urgent then short: J, L; short then urgent: L, J.
const routes=[['urgent','short'],['short','urgent']]
const recipient={revision:41,technician:'day',work:{remaining:[
 {id:'J',minutes:80,priority:20,zone:'west'},
 {id:'K',minutes:25,priority:18,zone:'north'},
 {id:'L',minutes:15,priority:2,zone:'east'}
],scheduled:[]}}
const wantFirst={minutes:119,weighted:22,remaining:1}
const wantSecond={minutes:107,weighted:22,remaining:1}
let old,sqlite,file,doc
try{
 mkdirSync(sources)
 old=memorySession(seed)
 const review=await old.compare(buildPlan(sources,routes))
 const original=old.evidence(review.id)
 assert.equal(digest(original),review.pin)
 assert.deepEqual(original.variants[1].draft.scheduled.map(x=>x.id),['C','G'])
 assert.deepEqual(original.variants[2].draft.scheduled.map(x=>x.id),['G','C'])
 const originalReceipt=old.approve(review.id,1,'old-authorized')
 // Export only evidence, as JSON, no owner metadata or approval receipt.
 const archivedPath=join(dir,'review-evidence.json')
 writeFileSync(archivedPath,JSON.stringify(original),{mode:0o600})
 rmSync(sources,{recursive:true})
 old.close()
 const archived=JSON.parse(readFileSync(archivedPath))
 assert.ok(!JSON.stringify(archived).includes(originalReceipt.id))
 const openFile=join(dir,'repair.json')
 writeFileSync(openFile,JSON.stringify(recipient))
 file=await session(openFile,{create:true})
 const db=new DatabaseSync(join(dir,'recipient.sqlite'))
 db.exec('CREATE TABLE docs(id TEXT PRIMARY KEY,body TEXT);CREATE TABLE audit(v TEXT);INSERT INTO audit VALUES(\'kept\')')
 db.prepare('INSERT INTO docs VALUES(?,?)').run('work',JSON.stringify(recipient))
 db.prepare('INSERT INTO docs VALUES(?,?)').run('other','{"untouched":true}')
 sqlite=sqliteDocumentSession(db,{table:'docs',id:'work',create:true})
 let pair={state:clone(recipient),epoch:0}
 doc=documentSession({read:()=>clone(pair),commit:(prior,next)=>{
    if(prior.epoch!==pair.epoch)return false
    pair={...clone(next),epoch:pair.epoch+1};return true
 }},{create:true})
 const memory=memorySession(recipient)
 let pin
 for(const [kind,s] of [['memory',memory],['file',file],['sqlite',sqlite],['generic',doc]]){
    assert.equal(s.history().length,0)
    await assert.rejects(s.compareArchived(archived,{expectedPin:'0'.repeat(64),compatible}),/pin mismatch/)
    await assert.rejects(s.compareArchived(archived,{expectedPin:review.pin}),/compatibility check/)
    // Altered outcomes fail replay even when the alleged pin is recomputed.
    const fabricated=clone(archived);fabricated.variants[1].metrics.weighted++
    await assert.rejects(s.compareArchived(fabricated,{expectedPin:digest(fabricated),compatible}),/replay changed/)
    let matchCalls=0
    const reused=await s.compareArchived(archived,{expectedPin:review.pin,compatible:(a,b)=>{
      matchCalls++;const ok=compatible(a,b);a.work.remaining.length=0;b.work.remaining.length=0;return ok
    }})
    assert.equal(matchCalls,1)
    assert.deepEqual(s.state(),recipient)
    assert.equal(s.history().length,1)
    assert.equal(s.history()[0].status,'prepared')
    assert.equal(reused.sourcePin,review.pin)
    assert.notEqual(reused.id,review.id)
    assert.notEqual(reused.pin,review.pin)
    if(pin)assert.equal(reused.pin,pin);else pin=reused.pin
    assert.deepEqual(reused.reused,[])
    assert.equal(reused.revision,41)
    const r=s.evidence(reused.id)
    assert.equal(r.spec.portable.sourcePin,review.pin)
    assert.equal(r.spec.programs.urgent,archived.spec.programs.urgent)
    assert.deepEqual(r.spec.base,recipient)
    assert.deepEqual(r.variants[1].draft.scheduled.map(x=>x.id),['J','L'])
    assert.deepEqual(r.variants[2].draft.scheduled.map(x=>x.id),['L','J'])
    assert.deepEqual(r.variants[1].metrics,wantFirst)
    assert.deepEqual(r.variants[2].metrics,wantSecond)
    assert.equal((await s.replay(reused.id)).matches,true)
    assert.throws(()=>s.recover(review.id,'adopt','old-authorized'),/unknown|damaged/i)
    assert.throws(()=>s.approve(review.id,1,'old-authorized'),/unknown|damaged/i)
    assert.throws(()=>s.recover(reused.id,'adopt','old-authorized'),/matching/)
    const a=s.approve(reused.id,2,'recipient-choice')
    assert.deepEqual(a.state,{...recipient,revision:42,work:r.variants[2].draft})
    assert.deepEqual(s.recover(reused.id,'adopt','recipient-choice'),a)
    const u=s.undo(reused.id,'recipient-reverse','recipient-choice')
    assert.deepEqual(u.state,{...recipient,revision:43})
    // Source archive is unchanged; a later recipient revision invalidates old approval.
    const stale=await s.compareArchived(archived,{expectedPin:review.pin,compatible})
    s.update(x=>{x.technician='new shift';x.revision++})
    assert.throws(()=>s.approve(stale.id,1,'stale'),/changed|revision/i)
    assert.equal(s.state().technician,'new shift')
    console.log(kind,'archived source removal, independent outcomes, receipt isolation, explicit adoption/reversal, stale refusal PASS')
 }
 const fileOwner=file.owner,sqliteOwner=sqlite.owner
 file.close();sqlite.close()
 file=await session(openFile,{owner:fileOwner});sqlite=sqliteDocumentSession(db,{table:'docs',id:'work',owner:sqliteOwner})
 for(const s of [file,sqlite]){
   const first=s.history()[0].id
   assert.equal((await s.replay(first)).matches,true)
   assert.equal(s.recover(first,'adopt','recipient-choice').state.revision,42)
 }
 assert.equal(db.prepare("SELECT body FROM docs WHERE id='other'").get().body,'{"untouched":true}')
 assert.equal(db.prepare('SELECT v FROM audit').get().v,'kept')
 sqlite.close();sqlite=null;db.close()
 const incompatible=memorySession({...recipient,work:{remaining:[{id:'bad',minutes:'30',priority:2,zone:'east'}],scheduled:[]}})
 await assert.rejects(incompatible.compareArchived(archived,{expectedPin:review.pin,compatible}),/incompatible recipient state/)
 assert.equal(incompatible.history().length,0)
 const missing=memorySession({revision:0,technician:'other',jobs:[]})
 await assert.rejects(missing.compareArchived(archived,{expectedPin:review.pin,compatible:()=>true}),/incompatible archived write field/)
 assert.equal(missing.history().length,0)
 const race=memorySession(recipient)
 await assert.rejects(race.compareArchived(archived,{expectedPin:review.pin,compatible:(a,b)=>{
   race.update(s=>{s.revision++;s.technician='shift change'})
   return compatible(a,b)
 }}),/state changed/)
 assert.equal(race.history().length,0)
 assert.equal(race.state().technician,'shift change')
 // The source may itself be a review extended from a different ancestor.
 // Recipient provenance records only source evidence pin, not old review IDs.
 const extendedSources=join(dir,'extended');mkdirSync(extendedSources)
 const ancestor=memorySession(seed)
 const earlier=await ancestor.compare(buildPlan(extendedSources,routes))
 const extra=await ancestor.extend(earlier.id,1,[['zone']])
 const extensionEvidence=ancestor.evidence(extra.id)
 assert.equal(extensionEvidence.spec.extension.review,earlier.id)
 assert.equal(extensionEvidence.spec.extension.pin,earlier.pin)
 rmSync(extendedSources,{recursive:true})
 ancestor.close()
 const extensionRecipient=memorySession(recipient)
 const freshExtension=await extensionRecipient.compareArchived(extensionEvidence,{expectedPin:extra.pin,compatible})
 const freshBundle=extensionRecipient.evidence(freshExtension.id)
 assert.equal(freshBundle.spec.extension,undefined)
 assert.equal(freshBundle.spec.portable.sourcePin,extra.pin)
 assert.deepEqual(freshBundle.spec.routes,[['urgent','short'],['urgent','short','zone']])
 assert.deepEqual(freshBundle.variants[2].draft.scheduled.map(x=>x.id),['J','L','K'])
 assert.ok(!JSON.stringify(freshBundle).includes(earlier.id))
 assert.equal((await extensionRecipient.replay(freshExtension.id)).matches,true)
 const localExtension=await extensionRecipient.extend(freshExtension.id,1,[['long']])
 const localBundle=extensionRecipient.evidence(localExtension.id)
 assert.equal(localBundle.spec.portable.sourcePin,extra.pin)
 assert.equal(localBundle.spec.extension.review,freshExtension.id)
 assert.equal(localBundle.spec.extension.pin,freshExtension.pin)
 assert.deepEqual(localBundle.variants[2].draft.scheduled.map(x=>x.id),['J','L','K'])
 assert.equal((await extensionRecipient.replay(localExtension.id)).matches,true)
 // Canonical order is observable to otherwise deterministic JS policies.
 // Capture both root and nested key order; compare against native ordinary
 // compare on a differently ordered, semantically equivalent recipient.
 const orderDir=join(dir,'order');mkdirSync(orderDir)
 const orderPlan=join(orderDir,'plan.json')
 writeFileSync(join(orderDir,'policy.mjs'),'export default s=>[Object.keys(s),Object.keys(s.record),Object.keys(s.record.z)]')
 writeFileSync(join(orderDir,'score.mjs'),'export default s=>({length:s.draft.length})')
 writeFileSync(orderPlan,JSON.stringify({schema:'compose.json/1',write:'draft',metric:'length',order:'max',score:'score.mjs',policies:{order:'policy.mjs'}}))
 const orderOriginal=memorySession({revision:0,tag:'source',draft:[],record:{a:1,z:{x:2,y:3}}})
 const orderReview=await orderOriginal.compare(orderPlan)
 const orderArchive=orderOriginal.evidence(orderReview.id)
 const orderRecipient={tag:'recipient',record:{z:{y:5,x:4},a:2},revision:7,draft:[]}
 const orderControl=memorySession(orderRecipient)
 const control=await orderControl.compare(orderPlan)
 const expectedOrder=[['draft','record','revision','tag'],['a','z'],['x','y']]
 assert.deepEqual(orderControl.evidence(control.id).variants[1].draft,expectedOrder)
 rmSync(orderDir,{recursive:true})
 orderOriginal.close();orderControl.close()
 const orderFilePath=join(dir,'order-recipient.json')
 writeFileSync(orderFilePath,JSON.stringify(orderRecipient))
 const orderFile=await session(orderFilePath,{create:true})
 const orderOwner=orderFile.owner
 const orderFresh=await orderFile.compareArchived(orderArchive,{expectedPin:orderReview.pin,
   compatible:(a,b)=>typeof a.record.a==='number'&&typeof b.record.a==='number'})
 assert.deepEqual(orderFile.evidence(orderFresh.id).variants[1].draft,expectedOrder)
 assert.equal((await orderFile.replay(orderFresh.id)).matches,true)
 const orderApplied=orderFile.approve(orderFresh.id,1,'order-choice')
 assert.deepEqual(orderApplied.state.draft,expectedOrder)
 orderFile.close()
 const orderReopen=await session(orderFilePath,{owner:orderOwner})
 assert.equal((await orderReopen.replay(orderFresh.id)).matches,true)
 assert.deepEqual(orderReopen.recover(orderFresh.id,'adopt','order-choice'),orderApplied)
 orderReopen.close()
 console.log('canonical root and two nested key orders match ordinary compare and survive durable replay/recovery PASS')
 const wrongRuntime=clone(archived);wrongRuntime.spec.node='v100.0.0'
 await assert.rejects(memory.compareArchived(wrongRuntime,{expectedPin:digest(wrongRuntime),compatible}),/original engine and Node version/)
 assert.deepEqual(JSON.parse(readFileSync(archivedPath)),archived)
 console.log('restart recovery, unrelated SQLite rows, incompatible source state, concurrent revision, runtime refusal, archived extension ancestry isolation, archive immutability PASS')
}finally{for(const s of [file,sqlite,doc])s?.close();rmSync(dir,{recursive:true,force:true})}
