import assert from 'node:assert/strict'
import {execFileSync,spawnSync} from 'node:child_process'
import {mkdtempSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {fileURLToPath} from 'node:url'
import {asyncDocumentSession,memorySession} from '../sdk/janus_compose.mjs'
import {openGitStore,REF} from '../examples/git-rollout/store.mjs'
const gitEnv=Object.fromEntries(Object.entries(process.env).filter(([k])=>!k.startsWith('GIT_')))
Object.assign(gitEnv,{GIT_CONFIG_NOSYSTEM:'1',GIT_CONFIG_GLOBAL:'/dev/null',GIT_TERMINAL_PROMPT:'0'})
const initial={revision:0,rollout:{percent:5,workers:2},dailyRequests:10000,region:'east'}
const plan={schema:'compose.json/1',write:'rollout',metric:'served',order:'max',maximum:{cost:40},
 score:'export default s=>({served:s.dailyRequests*s.rollout.percent/100,cost:s.rollout.workers*10})',
 policies:{conservative:'export default s=>({percent:10,workers:3})',balanced:'export default s=>({percent:20,workers:4})',aggressive:'export default s=>({percent:70,workers:6})'},
 routes:[['conservative'],['balanced'],['aggressive']]}
if(process.argv[2]==='--lost-ack'){
 const [repo,owner,id,index,key]=process.argv.slice(3)
 const store=await openGitStore(repo)
 const s=await asyncDocumentSession({read:store.read,async commit(prior,next){const result=await store.commit(prior,next);if(result===true)process.exit(91);return result}},{owner})
 await s.approve(id,Number(index),key)
 throw Error('expected exit before reply')
}else{
 const root=mkdtempSync(join(tmpdir(),'janus-git-rollout-')),repo=join(root,'config.git')
 const git=(...args)=>execFileSync('git',['-C',repo,...args],{encoding:'utf8',timeout:10000,env:gitEnv}).trim()
 const state=()=>JSON.parse(git('show',`${REF}:config.json`))
 const journal=()=>JSON.parse(git('show',`${REF}:janus.json`))
 const tip=()=>git('rev-parse','--verify',REF)
 const changed=()=>git('diff-tree','--no-commit-id','--name-only','-r',tip()).split('\n').sort()
 let s,mem
 try{
  execFileSync('git',['init','--bare','--quiet','--template=',repo],{timeout:10000,env:gitEnv})
  const store=await openGitStore(repo),other=await openGitStore(repo)
  await store.initialize(initial)
  const start=tip();git('update-ref','refs/heads/unrelated',start)
  assert.deepEqual(state(),initial)
  assert.equal(Object.hasOwn(await store.read(),'meta'),false)
  let race=false,knownFalse=0,writerTip
  const wrapped={read:store.read,async commit(prior,next){
   if(race){race=false
    const app=await other.read()
    assert.equal(await other.commit(app,{state:{...app.state,region:'west'},meta:app.meta}),true)
    writerTip=tip()
   }
   const ok=await store.commit(prior,next);if(ok===false)knownFalse++;return ok
  }}
  s=await asyncDocumentSession(wrapped,{create:true});const owner=s.owner
  assert.equal(journal().owner,owner)
  mem=memorySession(initial)
  const oracle=await mem.compare(plan),review=await s.compare(plan)
  assert.equal(oracle.pin,review.pin);assert.deepEqual(oracle.quotes,review.quotes)
  assert.equal(review.winner,2);assert.equal(review.quotes[3].eligible,false)
  assert.deepEqual(state(),initial);assert.deepEqual(changed(),['janus.json'])
  assert.deepEqual(await s.replay(review.id),{id:review.id,pin:review.pin,matches:true})
  race=true
  await assert.rejects(s.approve(review.id,1,'stale-attempt'),/document changed/)
  assert.equal(knownFalse,1);assert.equal(tip(),writerTip)
  const updated={...initial,region:'west'};assert.deepEqual(state(),updated)
  await assert.rejects(s.recover(review.id,'adopt','stale-attempt'),/no matching confirmed receipt/)
  s.close();s=await asyncDocumentSession(store,{owner})
  await assert.rejects(asyncDocumentSession(store,{owner:'wrong-original-owner'}),/different owner/)
  const fresh=await s.compare(plan),before=tip();assert.equal(fresh.winner,2)
  assert.notEqual(fresh.pin,review.pin);assert.deepEqual(state(),updated)
  s.close();s=undefined
  const child=spawnSync(process.execPath,[fileURLToPath(import.meta.url),'--lost-ack',repo,owner,fresh.id,'1','selected-conservative'],{encoding:'utf8',timeout:20000})
  assert.equal(child.status,91,child.stderr);assert.equal(child.stdout,'')
  const adoptedTip=tip();assert.notEqual(adoptedTip,before)
  assert.equal(git('rev-parse',`${adoptedTip}^`),before)
  assert.deepEqual(changed(),['config.json','janus.json'])
  const applied={...updated,revision:1,rollout:{percent:10,workers:3}}
  assert.deepEqual(state(),applied)
  s=await asyncDocumentSession(await openGitStore(repo),{owner})
  const saved=await s.recover(fresh.id,'adopt','selected-conservative')
  assert.deepEqual(saved.state,applied)
  assert.deepEqual(saved,journal().reviews.find(r=>r.id===fresh.id).adopt)
  await assert.rejects(s.recover(fresh.id,'adopt','wrong-key'),/no matching confirmed receipt/)
  assert.equal(tip(),adoptedTip)
  const reversed=await s.undo(fresh.id,'explicit-undo','selected-conservative')
  assert.equal(reversed.parent,saved.id)
  assert.deepEqual(state(),{...updated,revision:2})
  assert.deepEqual(changed(),['config.json','janus.json'])
  const finalTip=tip()
  s.close();s=await asyncDocumentSession(await openGitStore(repo),{owner})
  assert.deepEqual(await s.recover(fresh.id,'undo','explicit-undo'),reversed)
  assert.equal(tip(),finalTip)
  assert.equal(git('rev-parse','refs/heads/unrelated'),start)
  assert.equal(git('rev-list','--count',REF),'7')
  console.log(JSON.stringify({passed:true,owner,review:fresh.id,originalPin:review.pin,freshPin:fresh.pin,choice:1,winner:2,knownFalse,commits:7,lostChildStatus:91,finalState:state()}))
 }finally{s?.close();mem?.close();rmSync(root,{recursive:true,force:true})}
}
