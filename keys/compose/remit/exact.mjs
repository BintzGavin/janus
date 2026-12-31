// A unique open invoice with exactly this balance can be settled in full.
export default function exact({get,put,del}){
  for(const id of get('batch/current')){
    const p=get('incoming/'+id)
    if(!p)continue
    const matches=get('open/'+p.account).filter(k=>get('due/'+k).due===p.cents)
    if(matches.length!==1)continue
    const invoice=matches[0],key='due/'+invoice
    put(key,{...get(key),due:0})
    put('assigned/'+id,{...p,invoice})
    del('incoming/'+id)
  }
}
