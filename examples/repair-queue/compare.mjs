// A real local application: select the next service jobs without dispatching them.
import {mkdtempSync,writeFileSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {memorySession} from '../../sdk/janus_compose.mjs'

export const seed={revision:0,work:{remaining:[
 {id:'A',minutes:35,priority:8,zone:'east'},{id:'B',minutes:20,priority:4,zone:'west'},
 {id:'C',minutes:50,priority:10,zone:'east'},{id:'D',minutes:15,priority:3,zone:'north'},
 {id:'E',minutes:25,priority:7,zone:'west'},{id:'F',minutes:40,priority:5,zone:'north'},
 {id:'G',minutes:10,priority:2,zone:'east'},{id:'H',minutes:30,priority:6,zone:'north'}
],scheduled:[]},technician:'evening'}
const funcs={
 urgent:'(a,b)=>b.priority-a.priority||a.minutes-b.minutes||a.id.localeCompare(b.id)',
 short:'(a,b)=>a.minutes-b.minutes||b.priority-a.priority||a.id.localeCompare(b.id)',
 zone:'(a,b)=>Number(b.zone===last)-Number(a.zone===last)||b.priority-a.priority||a.id.localeCompare(b.id)',
 long:'(a,b)=>b.minutes-a.minutes||b.priority-a.priority||a.id.localeCompare(b.id)'
}
export function policy(name){
 return `export default s=>{
 const last=s.work.scheduled.at(-1)?.zone??'east';
 const next=[...s.work.remaining].sort(${funcs[name]})[0];
 if(!next)return s.work;
 return {remaining:s.work.remaining.filter(x=>x.id!==next.id),scheduled:[...s.work.scheduled,next]};
 }`
}
export function buildPlan(dir,routes){
 const files={}
 for(const name of ['urgent','short','zone','long']){const f=name+'.mjs';writeFileSync(join(dir,f),policy(name));files[name]=f}
 writeFileSync(join(dir,'score.mjs'),`export default s=>{
 let minutes=0,weighted=0,zone='east';
 for(const j of s.work.scheduled){minutes+=j.minutes+(j.zone===zone?0:12);zone=j.zone;weighted+=j.priority}
 return {minutes,weighted,remaining:s.work.remaining.length}
 }`)
 const plan=join(dir,'plan.json')
 writeFileSync(plan,JSON.stringify({schema:'compose.json/1',write:'work',score:'score.mjs',metric:'weighted',order:'max',maximum:{minutes:150},policies:files,routes,prefixReuse:true}))
 return plan
}
if(import.meta.url===new URL('file://'+process.argv[1]).href){
 const dir=mkdtempSync(join(tmpdir(),'repair-queue-'))
 try{
  const plan=buildPlan(dir,[['urgent','short'],['zone','urgent'],['short','zone'],['long','urgent','short']])
  const s=memorySession(seed)
  const r=await s.compare(plan)
  console.log(JSON.stringify({state:s.state(),choices:r.quotes,winner:r.winner},null,2))
  // The operator, not the comparison, decides which schedule to adopt.
  if(process.argv[2]==='--apply-best'&&r.winner!==null){
    console.log(JSON.stringify(s.approve(r.id,r.winner,'choose-schedule'),null,2))
    console.log(JSON.stringify(s.undo(r.id,'undo-schedule','choose-schedule'),null,2))
  }
  s.close()
 }finally{rmSync(dir,{recursive:true,force:true})}
}
