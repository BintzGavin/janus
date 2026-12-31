// Score draft assignments only. The receivables owner keeps control over posting.
export default function score(get){
  let applied=0,waiting=0,conflicts=0,overdue=0
  const cleared=new Set()
  for(const id of get('batch/current')){
    const a=get('assigned/'+id),pending=get('incoming/'+id)
    if(!!a===!!pending)throw Error('each payment must be pending or assigned')
    if(!a){waiting++;continue}
    if(!get('open/'+a.account).includes(a.invoice))throw Error('wrong account')
    const bill=get('due/'+a.invoice)
    if(bill.due<0)throw Error('negative balance')
    if(!bill.due)cleared.add(a.invoice)
    if(a.ref&&a.ref!==a.invoice)conflicts++
    if(bill.days>=30)overdue+=a.cents
    applied+=a.cents
  }
  return {applied,waiting,conflicts,overdue,cleared:cleared.size,value:10*applied+overdue+500*cleared.size}
}
