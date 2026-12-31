import {driver} from './driver.mjs'
import {bindLevel,listen} from './level.mjs'
export function keys(directory){
  const {ClassicLevel,selected}=driver(directory)
  return Object.freeze({ClassicLevel,selected,listen,bindLevel(db,app,options){
    if(!(db instanceof ClassicLevel))throw Error('use the selected ClassicLevel instance')
    return bindLevel(db,app,options)
  }})
}
