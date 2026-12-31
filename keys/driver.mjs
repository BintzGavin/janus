// Called only with a trusted, application-selected package directory.
import {readFileSync,realpathSync} from 'node:fs'
import {join,isAbsolute} from 'node:path'
import {createHash} from 'node:crypto'
import {createRequire} from 'node:module'
import {pathToFileURL} from 'node:url'
const require=createRequire(import.meta.url)
export function driver(dir){
  if(!dir||!isAbsolute(dir))throw Error('pass the absolute path to the existing classic-level package directory')
  const root=realpathSync(dir)
  const pkg=JSON.parse(readFileSync(join(root,'package.json')))
  if(pkg.name!=='classic-level'||pkg.version!=='3.0.0')throw Error('expected classic-level 3.0.0')
  if(process.platform!=='linux'||process.arch!=='x64'||process.version!=='v24.22.3')throw Error('Keys requires Linux x64 and Node 24.22.3')
  const path=realpathSync(join(root,'prebuilds/linux-x64/classic-level.node'))
  const sha256=createHash('sha256').update(readFileSync(path)).digest('hex')
  if(sha256!=='48843c7375f755db2b80d37bc26b075b74df584820b26dd1dc9cd7b323575143')throw Error('different classic-level native build')
  const {ClassicLevel}=require(root)
  if(!require.cache[path]||typeof ClassicLevel?.prototype?.getSync!=='function')throw Error('expected the qualified native driver and synchronous reads')
  return {ClassicLevel,selected:{name:pkg.name,version:pkg.version,root,sha256}}
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){
  try{console.log(JSON.stringify(driver(process.argv[2]).selected))}
  catch(error){console.error(error.message);process.exitCode=1}
}
