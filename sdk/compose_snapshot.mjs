// Internal one-read input for Compose's existing whole-route reuse.
// Not a new wire operation, store API, durable cache or receipt.
export const composeSnapshot=Symbol('janus.composeSnapshot')
export function validateReuse(reuse,review){
  if(review!==undefined&&(reuse!==true||typeof review!=='string'||!/^[0-9a-f]{64}$/.test(review)||review.length!==64))throw Error('expected reuseReview to be a same-owner review ID with reuse enabled')
}
