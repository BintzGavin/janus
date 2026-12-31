// Follow a valid remittance reference, allowing partial settlement.
export default function reference({get,put,del}){
  for(const id of get('batch/current')){
    const p=get('incoming/'+id)
    if(!p?.ref||!get('open/'+p.account).includes(p.ref))continue
    const k='due/'+p.ref, bill=get(k)
    if(bill.due<p.cents)continue
    put(k,{...bill,due:bill.due-p.cents})
    put('assigned/'+id,{...p,invoice:p.ref})
    del('incoming/'+id)
  }
}
