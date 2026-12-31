// Compile-only coverage for public SDK types; do not execute this file.
import {client, type Target, type Client, type Receipt} from '../sdk/janus.mjs'
type Choice={policy:string}
type Quote={cost:number,ok:boolean}
type State={revision:number}
async function checkTypes(target:Target, c:Client<Choice,Quote,State>) {
  const typed=await client<Choice,Quote,State>(target)
  const review=await typed.review([{policy:'tariff'}],'cost','min')
  const amount:number=review.quotes[0].cost
  const receipt:Receipt<Choice,Quote,State>=await c.recover(review.id,'adopt','request')
  const revision:number=receipt.state.revision
  // @ts-expect-error unknown metric is not a quote field
  await c.review([{policy:'tariff'}],'unknown','min')
  // @ts-expect-error choice must conform to the declared application input
  await c.review([{policy:17}],'cost')
  // @ts-expect-error receipt recovery has a closed action set
  await c.recover(review.id,'redo','request')
  // @ts-expect-error mutation keys are strings
  await c.approveKeyed(review.id,0,123)
  // @ts-expect-error mutually exclusive descriptors
  const ambiguous:Target={schema:'janus.target/1',owner:'owner',project:'/p',socket:'/s'}
  return [amount,revision,ambiguous]
}
