// Independent frozen application inputs and expected selected changes.
// All values synthetic, ordinary app-owned JSON.
const catalog=Array.from({length:220},(_,i)=>({sku:'part-'+i,label:'Replacement assembly '+i,unitCents:50+i,leadDays:i%8+1}))
const assets=Array.from({length:180},(_,i)=>({asset:'unit-'+i,room:'floor-'+i%8,condition:i%4,description:'Scheduled mechanical inspection '+i}))
const beforeStock={lines:[{sku:'part-1',qty:4},{sku:'part-2',qty:9}],notes:{zone:'north'},obsolete:true}
const chosenStock={lines:[{sku:'part-1',qty:7},{sku:'part-2',qty:2}],notes:{'rack/a~b':'priority',zone:'north'}}
const largeStock={...chosenStock,notes:{...chosenStock.notes,description:'café '.repeat(100),['path-'+('x'.repeat(520))]:'long-key'}}
const beforeWork={queue:[{id:'unit-1',hours:2},{id:'unit-2',hours:4}],settings:{crew:'red',priority:2},labels:['open','urgent']}
const chosenWork={queue:[{id:'unit-1',hours:2},{id:'unit-2',hours:3}],settings:{crew:'blue',priority:2},labels:['open','urgent']}
const lengthWork={...chosenWork,queue:[...chosenWork.queue,{id:'unit-3',hours:1}],settings:{...chosenWork.settings,comment:'x'.repeat(900)}}
export const apps=[
 {name:'supplier',initial:{revision:0,catalog,reorder:beforeStock},plan:{schema:'compose.json/1',write:'reorder',metric:'value',order:'max',score:'export default s=>({value:s.reorder.lines.reduce((n,x)=>n+x.qty,0)})',drafts:{selected:chosenStock,large:largeStock}},
  expected:[{path:'/lines/0/qty',kind:'replace',before:4,after:7},{path:'/lines/1/qty',kind:'replace',before:9,after:2},{path:'/notes/rack~1a~0b',kind:'add',after:'priority'},{path:'/obsolete',kind:'remove',before:true}],
  largePath:'/notes/path-'+('x'.repeat(520)),largeValuePath:'/notes/description',largeValue:largeStock.notes.description},
 {name:'maintenance',initial:{revision:0,assets,allocation:beforeWork},plan:{schema:'compose.json/1',write:'allocation',metric:'value',order:'min',score:'export default s=>({value:s.allocation.queue.reduce((n,x)=>n+x.hours,0)})',drafts:{selected:chosenWork,large:lengthWork}},
  expected:[{path:'/queue/1/hours',kind:'replace',before:4,after:3},{path:'/settings/crew',kind:'replace',before:'red',after:'blue'}],
  largeValuePath:'/settings/comment',largeValue:lengthWork.settings.comment,changedLengthPath:'/queue'}
]
