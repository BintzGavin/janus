import type {Evidence, NativePythonDraftSpec} from '../sdk/janus_compose.mjs'
interface State{revision:number;stock:number}
declare const evidence:Evidence<State,'remaining','stock'>
const value:number=evidence.spec.base.stock
if(evidence.spec.policyIdentity!==undefined){
 const native:NativePythonDraftSpec<State,'remaining','stock'>=evidence.spec
 const absent:undefined=native.score
 void absent
}else{
 const source:string=evidence.spec.score
 void source
}
void value
