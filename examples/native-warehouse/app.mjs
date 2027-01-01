export function view(s){return {revision:s.revision,stock:s.stock,shipped:s.shipped}}
export function quote(s,{units}){
 return {ok:Number.isSafeInteger(units)&&units>0&&units<=s.stock,fulfill:units,cost:units*3,remaining:s.stock-units}
}
export function apply(s,x){
 const q=quote(s,x);if(!q.ok)throw Error('insufficient stock')
 s.prior={stock:s.stock,shipped:s.shipped}
 s.stock=q.remaining;s.shipped+=q.fulfill;s.revision++
}
export function undo(s){
 if(!s.prior)throw Error('nothing to undo')
 s.stock=s.prior.stock;s.shipped=s.prior.shipped;delete s.prior;s.revision++
}
