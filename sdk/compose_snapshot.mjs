// Internal one-read input for Compose's existing whole-route reuse.
// Not a new wire operation, store API, durable cache or receipt.
export const composeSnapshot=Symbol('janus.composeSnapshot')
// Experimental only: exact registered internal Compose identity-view apps.
// WeakMap lookup never probes a generic application's properties or Proxy traps.
const composeQuoteBatches=new WeakMap()
// Exact internal identity-view apps only; no generic property probes.
const composeReadBorrowApps=new WeakSet()
export function registerComposeReadBorrow(app){composeReadBorrowApps.add(app)}
export function hasComposeReadBorrow(app){return composeReadBorrowApps.has(app)}
export function registerComposeQuoteBatch(app,callback){composeQuoteBatches.set(app,callback)}
export function getComposeQuoteBatch(app){return composeQuoteBatches.get(app)}
export function validateReuse(reuse,review){
  if(review!==undefined&&(reuse!==true||typeof review!=='string'||!/^[0-9a-f]{64}$/.test(review)||review.length!==64))throw Error('expected reuseReview to be a same-owner review ID with reuse enabled')
}
