// Read-only Pareto analysis of metrics already stored in a verified review.
import {need,plain,digest} from './compose_engine.mjs'
export function frontier(bundle,id,objectives){
  need(plain(objectives),'expected objective object')
  const keys=Object.keys(objectives)
  need(keys.length>=1&&keys.length<=8&&keys.every(k=>['min','max'].includes(objectives[k])),'expected 1–8 min/max objectives')
  const rows=bundle.variants.map((v,index)=>{
    need(keys.every(k=>Object.hasOwn(v.metrics,k)&&Number.isSafeInteger(v.metrics[k])),'objective missing or not integer in saved metrics')
    return {index,strategy:v.label,metrics:Object.fromEntries(keys.map(k=>[k,v.metrics[k]])),
      considered:index===0?!Object.keys(v.excess).length:v.eligible,adoptable:v.eligible}
  })
  const better=(a,b,k)=>objectives[k]==='min'?a.metrics[k]<b.metrics[k]:a.metrics[k]>b.metrics[k]
  const dominates=(a,b)=>keys.every(k=>!better(b,a,k))&&keys.some(k=>better(a,b,k))
  const candidates=rows.filter(r=>r.considered)
  for(const r of rows){
    const witness=r.considered?candidates.find(c=>dominates(c,r)):undefined
    r.status=!r.considered?'excluded':witness?'dominated':'frontier'
    r.dominatedBy=witness?.index??null
  }
  return {id,pin:digest(bundle),revision:bundle.spec.base.revision,objectives,
    frontier:rows.filter(r=>r.status==='frontier').map(r=>r.index),rows}
}
