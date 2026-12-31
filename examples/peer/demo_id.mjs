import {readFileSync} from 'node:fs'
import {join} from 'node:path'
export function fixtures(root){
  const read=x=>readFileSync(join(root,x))
  const cert=role=>read(role+'.pem')
  return {cert,identity:role=>({ca:cert('ca'),key:read(role+'.key'),cert:cert(role)}),
    enrollment:['observer','planner','decider'].map(role=>({cert:cert(role),role}))}
}
