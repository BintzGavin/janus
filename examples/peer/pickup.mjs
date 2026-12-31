// Donation pickup from the original Peer 1 JSON fixture.
export const choices=[{van:'local'},{van:'express'},{van:'cargo'}]
const fleet={local:[12,460],express:[18,650],cargo:[28,830]}
export const donation={
  view:d=>d,
  quote(d,{van}){
    if(!Object.hasOwn(fleet,van))throw Error('unknown van')
    const [limit,cents]=fleet[van]
    return {ok:!d.trip&&d.boxes<=limit,boxes:d.boxes,cents}
  },
  apply(d,{van}){d.trip={van,boxes:d.boxes};d.revision++},
  undo(d){d.trip=null;d.revision++}
}
