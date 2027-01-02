// Recorded application-scored draft evidence is portable for decisions,
// but intentionally has no replayable JavaScript policy source.
import {need,plain,digest} from './compose_engine.mjs'
export const NATIVE_DRAFT_ENGINE='compose.native-python-drafts/1'
const name=x=>typeof x==='string'&&/^[a-zA-Z][a-zA-Z0-9_]{0,63}$/.test(x)&&!/[^a-zA-Z0-9_]/.test(x)
const reserved=new Set(['strategy','eligible','excess','changed','effect'])
const exact=(o,keys)=>plain(o)&&Object.keys(o).length===keys.length&&keys.every(k=>Object.hasOwn(o,k))
export function requireSourceReplay(spec){
  need(spec?.engine!==NATIVE_DRAFT_ENGINE,'recorded native drafts have no replayable JavaScript policy; compare again in the application')
}
export function validateNativeDraftBundle(bundle){
  const spec=bundle?.spec
  if(spec?.engine!==NATIVE_DRAFT_ENGINE)return
  need(exact(spec,['engine','schema','write','metric','order','maximum','names','base','policyIdentity'])&&spec.schema==='compose.json/1','invalid native draft evidence')
  const {base,write,metric,order,maximum,names,policyIdentity}=spec
  need(plain(base)&&Number.isSafeInteger(base.revision)&&base.revision>=0&&!Object.hasOwn(base,'_janus')&&name(write)&&write!=='revision'&&Object.hasOwn(base,write)&&name(metric)&&!reserved.has(metric)&&['min','max'].includes(order)&&typeof policyIdentity==='string'&&policyIdentity.length>=1&&policyIdentity.length<=128&&!/[^\x20-\x7e]/.test(policyIdentity),'invalid native draft plan')
  need(Array.isArray(names)&&names.length>=1&&names.length<=64&&names.every(n=>name(n)&&n!=='current')&&new Set(names).size===names.length,'invalid native draft names')
  need(plain(maximum)&&Object.keys(maximum).length<=32&&Object.entries(maximum).every(([k,v])=>name(k)&&!reserved.has(k)&&Number.isSafeInteger(v)),'invalid native draft limits')
  need(exact(bundle,['spec','scope','variants'])&&bundle.scope===digest(spec),'invalid native draft evidence scope')
  const labels=['current',...names],variants=bundle.variants
  need(Array.isArray(variants)&&variants.length===labels.length,'invalid native draft variants')
  for(const [i,v] of variants.entries()){
    need(exact(v,['label','metrics','draft','excess','changed','eligible'])&&v.label===labels[i],'invalid native draft variant')
    const {metrics,draft}=v
    need(plain(metrics)&&Object.keys(metrics).length>=1&&Object.keys(metrics).length<=32&&Object.entries(metrics).every(([k,x])=>name(k)&&!reserved.has(k)&&Number.isSafeInteger(x))&&Object.hasOwn(metrics,metric)&&Object.keys(maximum).every(k=>Object.hasOwn(metrics,k)),'invalid native draft metrics')
    const excess=Object.fromEntries(Object.entries(maximum).filter(([k,x])=>metrics[k]>x).map(([k,x])=>[k,metrics[k]-x]))
    need(Object.values(excess).every(Number.isSafeInteger),'native draft limit excess outside safe range')
    const changed=digest(draft)!==digest(base[write])
    need(digest(v)===digest({label:labels[i],metrics,draft,excess,changed,eligible:changed&&Object.keys(excess).length===0}),'invalid native draft variant evidence')
  }
  need(digest(variants[0].draft)===digest(base[write]),'invalid current native draft')
}
