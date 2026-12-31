export function view(d){return structuredClone({edition:d.edition,palette:d.palette,pending:d.pending})}
export function quote(d,{color,coats}={}){
 if(typeof color!=='string'||!Number.isSafeInteger(coats)||coats<1||coats>100)return {ok:false}
 const r=d.palette.find(x=>x.color===color)
 if(!r)return {ok:false}
 const grams=r.dose*coats+r.primer
 return {ok:r.grams>=grams,grams,left:r.grams-grams}
}
export function apply(d,x){
 const q=quote(d,x);if(!q.ok)throw Error('invalid')
 d.palette.find(r=>r.color===x.color).grams=q.left
 d.pending.push({ref:++d.edition,color:x.color,coats:x.coats})
 d.reversals.push({color:x.color,grams:q.grams})
}
export function undo(d){
 if(!d.reversals.length)throw Error('empty')
 const x=d.reversals.pop()
 d.palette.find(r=>r.color===x.color).grams+=x.grams
 d.pending.pop();d.edition++
}
export function seal(d){d.reversals=[]}
