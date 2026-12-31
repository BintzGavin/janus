// Stage one offline sync manifest. This application never sends the files.
export function view({revision,capacity,files,queue}){return {revision,capacity,files,queue}}
export function quote(d,{order}){
  const by={
    usage:(a,b)=>b.use-a.use,
    density:(a,b)=>b.use*a.size-a.use*b.size,
    small:(a,b)=>a.size-b.size
  }
  if(!Object.hasOwn(by,order))throw Error('unknown ordering')
  let remaining=d.capacity,uses=0
  const zones=new Set(),steps=[]
  for(const file of d.files.slice().sort(by[order])){
    if(file.size>remaining)continue
    steps.push(file.id)
    remaining-=file.size
    uses+=file.use
    zones.add(file.zone)
  }
  return {ok:steps.length>0,score:uses+4*zones.size,steps,remaining}
}
export function apply(d,x){
  const q=quote(d,x)
  if(!q.ok)throw Error('no guides fit')
  d.queue.push({batch:String(++d.revision),files:q.steps})
}
export function undo(d){
  if(d.queue.at(-1)?.batch!==String(d.revision))throw Error('not current')
  d.queue.pop()
  d.revision++
}
