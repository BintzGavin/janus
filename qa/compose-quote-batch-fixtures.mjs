// Frozen independent application workloads; no access to compiler internals.
const routes=[]
for(let n=1;n<=5;n++)for(let bits=0;bits<(1<<n);bits++)
    routes.push(Array.from({length:n},(_,i)=>bits&(1<<i)?'second':'first'))
const equipment=Array.from({length:420},(_,i)=>({id:'asset-'+i,zone:'zone-'+i%13,priority:i%11+1,description:'Quarterly inspection for drive assembly '+i,available:i%7!==0}))
const suppliers=Array.from({length:380},(_,i)=>({id:'sku-'+i,region:'region-'+i%9,minimum:i%17+1,lead:i%6+1,label:'Standard replenishment item '+i}))
const maintenance={
 name:'maintenance',initial:{revision:0,scenario:'maintenance',equipment,work:{checked:0,fixed:0}},
 plan:{schema:'compose.json/1',write:'work',metric:'value',order:'max',prefixReuse:true,routes,
  score:'export default s=>({value:s.work.checked+4*s.work.fixed,spent:s.work.checked+2*s.work.fixed})',
  maximum:{spent:9},
  policies:{
   first:'export default s=>({checked:s.work.checked+1,fixed:s.work.fixed})',
   second:'export default s=>({checked:s.work.checked,fixed:s.work.fixed+(s.work.fixed<s.work.checked?1:0)})'}},
 oracle(route){let checked=0,fixed=0;for(const op of route){if(op==='first')checked++;else if(fixed<checked)fixed++}return {draft:{checked,fixed},metrics:{value:checked+4*fixed,spent:checked+2*fixed}}}
}
const inventory={
 name:'inventory',initial:{revision:0,scenario:'inventory',suppliers,stock:{onHand:4,sold:0,received:0}},
 plan:{schema:'compose.json/1',write:'stock',metric:'value',order:'max',prefixReuse:true,routes,
  score:'export default s=>({value:8*s.stock.sold-s.stock.received,received:s.stock.received})',
  maximum:{received:6},
  policies:{
   first:'export default s=>({onHand:s.stock.onHand- Math.min(2,s.stock.onHand),sold:s.stock.sold+Math.min(2,s.stock.onHand),received:s.stock.received})',
   second:'export default s=>({onHand:s.stock.onHand+3,sold:s.stock.sold,received:s.stock.received+3})'}},
 oracle(route){let available=4,sold=0,received=0;for(const op of route){if(op==='first'){const shipment=available<2?available:2;available-=shipment;sold+=shipment}else{available+=3;received+=3}}return {draft:{onHand:available,sold,received},metrics:{value:8*sold-received,received}}}
}
export const apps=[maintenance,inventory]
export function expected(x){
 const old=x.initial[x.plan.write], variants=[[],...x.plan.routes].map(route=>{
    const event=x.oracle(route),changed=JSON.stringify(event.draft)!==JSON.stringify(old),excess={}
    for(const [key,max] of Object.entries(x.plan.maximum))if(event.metrics[key]>max)excess[key]=event.metrics[key]-max
    return {label:route.join('+')||'current',...event,eligible:changed&&!Object.keys(excess).length,excess,changed}
 })
 let winner=null
 for(let i=0;i<variants.length;i++)if(variants[i].eligible&&(winner===null||variants[i].metrics.value>variants[winner].metrics.value))winner=i
 return {variants,winner}
}
