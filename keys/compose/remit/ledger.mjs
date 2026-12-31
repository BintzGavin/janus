const put=(key,value)=>({type:'put',key,value})
export function batch(seed=7){
  const changes=[],ids=[]
  let state=seed
  function random(n){state=(state*48271)%2147483647;return state%n}
  for(let j=0;j<5;j++){
    const account='buyer-'+j
    const bills=[0,1,2,3].map(i=>'invoice-'+j+'-'+i)
    const amount=100*(10+random(60)),other=amount+100*(3+random(14))
    const dues=[amount,other,other+amount,300+random(8)*100]
    changes.push(put('open/'+account,bills))
    bills.forEach((k,i)=>changes.push(put('due/'+k,{due:dues[i],days:60-17*i+random(10)})))
    const incoming=[
      {account,cents:amount,ref:null},
      {account,cents:other,ref:bills[1]},
      {account,cents:random(2)?amount:dues[3],ref:null},
      {account,cents:random(2)?other:300,ref:random(2)?bills[2]:null}
    ]
    incoming.forEach((p,i)=>{
      const id='payment-'+j+'-'+i
      ids.push(id);changes.push(put('incoming/'+id,p))
    })
  }
  return [put('revision',40),put('batch/current',ids),...changes]
}
export function credit(get){
  const key='due/invoice-0-0'
  return [put(key,{...get(key),due:0}),put('memo/credit-47','account credit')]
}
export async function seed(db,n=7,historical=0){
  const ops=batch(n)
  for(let i=0;i<historical;i++){
    ops.push(put('due/archive-'+i,{due:0,days:0,description:'Archived workshop invoice '+i+' '+'.'.repeat(180)}))
    if(ops.length>499)await db.batch(ops.splice(0))
  }
  for(let i=0;i<64;i++)ops.push(put('memo/'+i,{note:'kept',i}))
  await db.batch(ops,{sync:true})
}
