const put=(key,value)=>({type:'put',key,value})
const del=key=>({type:'del',key})
// A single shipment may be split. Per-supplier costs include separate dispatch fees.
export const shipping={
  contract:'dispatch/1',metric:'cents',order:'min',
  seed:{revision:10,'stock/north':9,'stock/south':12,'order/47':8,'pending/47':true},
  choices:[{north:8},{north:0},{north:4}],
  view:get=>({north:get('stock/north'),south:get('stock/south'),open:get('pending/47')??false,manifest:get('ship/47')??null}),
  plan(get,{north}){
    const south=get('order/47')-north,a=get('stock/north'),b=get('stock/south')
    const ok=!!get('pending/47')&&Number.isSafeInteger(north)&&north>=0&&south>=0&&a>=north&&b>=south
    const cents=(north?180+15*north:0)+(south?70+42*south:0)
    return {quote:{ok,cents,packages:Number(north>0)+Number(south>0)},changes:ok?[
      put('stock/north',a-north),put('stock/south',b-south),del('pending/47'),put('ship/47',{north,south,cents})]:[]}
  },
  edit:get=>[put('stock/north',get('stock/north')-6),put('counter/other',6)]
}
// A local media library trades free space against the cost of retrieving evicted assets.
export const media={
  contract:'offline-cache/1',metric:'seconds',order:'min',
  seed:{revision:5,required:70,'file/intro':[30,8],'file/lesson':[40,11],'file/feature':[90,34],'file/credits':[45,16]},
  choices:[{files:['intro','lesson']},{files:['feature']},{files:['credits','lesson']}],
  view:get=>({required:get('required'),removed:get('evictions')??[],remaining:['intro','lesson','feature','credits'].filter(k=>get('file/'+k))}),
  plan(get,{files}){
    if(!Array.isArray(files)||!files.length||new Set(files).size!==files.length||
       !files.every(k=>['intro','lesson','feature','credits'].includes(k)))throw Error('unknown or duplicate asset')
    const rows=files.map(k=>get('file/'+k)),mb=rows.reduce((n,r)=>n+(r?.[0]??0),0)
    const ok=rows.every(Boolean)&&mb>=get('required')
    return {quote:{ok,mb,seconds:rows.reduce((n,r)=>n+(r?.[1]??0),0)},changes:ok?[
      ...files.map(k=>del('file/'+k)),put('evictions',files)]:[]}
  },
  edit:get=>[put('required',get('required')+10),put('downloads/queued',10)]
}
export async function seed(db,app,n=0){
  const rows=Object.entries(app.seed).map(([k,v])=>put(k,v))
  for(let i=0;i<n;i++)rows.push(put('other/'+i,{tag:i,body:'a'.repeat(320)}))
  await db.batch(rows,{sync:true})
}
