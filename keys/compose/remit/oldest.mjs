// Apply sufficient unreferenced payments to the oldest compatible invoice.
export default function oldest({get,put,del}){
  for(const id of get('batch/current')){
    const p=get('incoming/'+id)
    if(!p||p.ref)continue
    const candidates=get('open/'+p.account).map(invoice=>({invoice,...get('due/'+invoice)}))
    const bill=candidates.filter(b=>b.due>=p.cents).sort((a,b)=>b.days-a.days)[0]
    if(!bill)continue
    const key='due/'+bill.invoice
    put(key,{...get(key),due:bill.due-p.cents})
    put('assigned/'+id,{...p,invoice:bill.invoice})
    del('incoming/'+id)
  }
}
