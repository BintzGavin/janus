import {asyncDocumentSession,executableDocumentStore} from '@swirlcreative/janus/compose'
const [classes,file,op,owner,...args]=process.argv.slice(2)
const plan={schema:'compose.json/1',write:'orders',metric:'priority',order:'max',
 score:'export default s=>({priority:s.orders.filter(x=>x.assigned).reduce((n,x)=>n+x.priority,0)})',
 policies:{inspect:'export default s=>s.orders.map((x,i)=>({...x,assigned:i===0}))',repair:'export default s=>s.orders.map((x,i)=>({...x,assigned:i===1}))'},routes:[['inspect'],['repair']]}
const mode=op==='lose'?'after':'normal'
const storage=executableDocumentStore(process.env.JANUS_JAVA,['-cp',classes,'WorkOrders',file,mode],{timeoutMs:10000})
let s
try{
 s=await asyncDocumentSession(storage,op==='init'?{create:true}:{owner})
 const val=op==='init'?{owner:s.owner}:op==='compare'?await s.compare(plan):
  await s[op==='lose'?'approve':op](...args.map(JSON.parse))
 console.log(JSON.stringify(val))
}catch(e){console.error(String(e));process.exitCode=1}finally{s?.close()}
