// One trusted CLI request. Reuse janus_compose.mjs directly inside a Node owner.
import {readFileSync} from 'node:fs'
import {session} from './janus_compose.mjs'
import {source,evaluate,digest,need,offers} from './compose_engine.mjs'
async function main({cfg,op,args,fresh,inlinePlan}){
  const {file,plan,owner}=cfg
  need(inlinePlan===undefined||op==='compare'&&inlinePlan!==null&&typeof inlinePlan==='object'&&!Array.isArray(inlinePlan),'inline plans require a comparison')
  if(op==='preview'||op==='init'||op==='attach'){
    const {_janus,...base}=JSON.parse(readFileSync(file))
    need(Number.isSafeInteger(base.revision)&&base.revision>=0,'expected nonnegative integer revision')
    const spec=source(plan,base)
    if(op==='preview'){
      const {bundle,execution}=await evaluate(spec)
      const quotes=offers(bundle),{metric,order}=spec
      const winner=quotes.map((q,i)=>i).filter(i=>quotes[i].eligible)
        .sort((i,j)=>(quotes[i][metric]-quotes[j][metric])*(order==='min'?1:-1))[0]??null
      return {pin:digest(bundle),revision:base.revision,metric,order,maximum:spec.maximum,quotes,winner,...(spec.prefixReuse!==undefined?{execution}:{})}
    }
    if(op==='init')need(_janus===undefined,'already enabled, use the original owner with attach')
  }
  const s=await session(file,{owner,create:op==='init'})
  const [id,index]=args
  try{
    switch(op){
      case 'init':case 'attach':return {...cfg,owner:s.owner}
      case 'compare':return await s.compare(inlinePlan===undefined?plan:inlinePlan,{reuse:!fresh})
      case 'extend':return await s.extend(...args)
      case 'frontier':return s.frontier(...args)
      case 'history':return s.history()
      case 'state':return s.state()
      case 'export':return s.evidence(id)
      case 'diff':{
        const b=s.evidence(id),v=b.variants[index]
        need(v,'missing branch')
        return {pin:digest(b),index,maximum:b.spec.maximum,field:b.spec.write,before:b.spec.base[b.spec.write],...v}
      }
      case 'replay':return await s.replay(id)
      case 'approve':case 'recover':case 'undo':return s[op](...args)
      default:throw Error('unsupported operation')
    }
  }finally{s.close()}
}
try{console.log(JSON.stringify(await main(JSON.parse(readFileSync(0)))))}
catch(e){console.error(e.message);process.exitCode=1}
