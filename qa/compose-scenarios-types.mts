import {compareScenarios, memorySession, type InlinePlan, type ScenarioReport} from '../sdk/janus_compose.mjs'
interface State {revision:number; capacity:number; contract:string; work:{remaining:{id:string}[]}}
const p:InlinePlan<'served'|'overtime','work'>={schema:'compose.json/1',write:'work',metric:'served',order:'max',score:'export default s=>({served:0,overtime:0})',policies:{policy:'export default s=>s.work'}}
const state:State={revision:0,capacity:10,contract:'repair/1',work:{remaining:[]}}
async function proof(){
 const r:ScenarioReport<State,'served'|'overtime','work'>=await compareScenarios(p,[{id:'case',state}]);const branch=r.cases[0];const n:number=branch.evidence.spec.base.capacity;const sign:'better'|'equal'|'worse'=r.rows[0].cases[0].relation
 const live=memorySession<State,'served'|'overtime','work'>(state)
 try{await live.compareArchived(branch.evidence,{expectedPin:branch.pin,compatible:(a,b)=>a.contract===b.contract})}finally{live.close()}
 // @ts-expect-error missing required revision
 await compareScenarios(p,[{id:'broken',state:{work:{remaining:[]}}}])
 // @ts-expect-error scenario reports do not contain a review/approval winner
 const winner:number=r.winner
 return [n,sign,winner]
}
void proof
