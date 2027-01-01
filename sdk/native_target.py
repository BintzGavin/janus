"""Native proposal protocol adapter. The active project or service owns all receipts."""
import json,sys,shutil
from pathlib import Path
if __package__:
    from .janus import client
else:
    from janus import client
if __package__:
    from .janus_owner import check,raw
else:
    from janus_owner import check,raw

def plan(h,owner,i,gate):
    check(type(i)is int and 0<=i<len(h['inputs']),'bad index')
    q=h['quotes'][i]
    check(q[gate]is True,'excluded')
    return dict(decision=h['id'],store=owner,base=h['revision'],index=i,input=h['inputs'][i],
                quote=q,score=q[h['metric']]*(1 if h['order']=='min'else -1))

def handle(owner,id,gate,node,state,mode,body):
    check(mode=='oneshot','expected native proposal client')
    req=json.loads(body)
    action,q=req['action'],req['params']
    with client(state,node=None if node=='-'else node)as c:
        check(c.owner==owner,'wrong target owner')
        h=c.inspect(id)
        check(h['status']!='archived'and h['id']==id and h['owner']==owner,'wrong or archived decision')
        if action=='preview':return plan(h,owner,q['index'],gate)
        key=q['key']
        check(type(key)is str and key and key.isascii()and len(key)<=128,'invalid key')
        if action=='adopt':
            p=json.loads(q['plan'])
            check(raw(p)==raw(plan(h,owner,p['index'],gate)),'wrong preview')
            c.approve_keyed(id,p['index'],key)
        elif action=='undo':
            check(q['store']==owner,'wrong target')
            c.undo_keyed(id,key,q['parent'])
        else:check(action=='receipt','unsupported action')
        if action!='receipt':h=c.inspect(id)
        keys=h.get('requests',{})
        name=next((k for k,v in keys.items()if v==key),None)
        check(name in ('adopt','undo')and action in (name,'receipt')and h.get(name),'receipt unavailable')
        event=h[name]
        if name=='undo':check(event['parent']==h['adopt']['id'],'wrong parent receipt')
        return dict(action=name,store=owner,key=key,revision=event['base']+1,linkId=event['id'],
                    plan=plan(h,owner,h['index'],gate),parent=keys['adopt']if name=='undo'else '')

def configure(target,id,destination,gate='ok',flow=None):
    bridge=Path(__file__).resolve()
    with client(target)as c:
        h=c.inspect(id)
        check(h['status']=='prepared'and c.history()[-1]['id']==id,'choose the latest open review')
        check(raw(c.state())==raw(h['before']),'resume before configuring')
        options=[dict(label='i'+str(i),params=dict(index=i))for i,q in enumerate(h['quotes'])if q[gate]]
        check(options,'no eligible choices')
        sources=sorted(str(p)for p in bridge.parent.iterdir()if p.suffix in ('.mjs','.py'))
        # Some prior clients launch providers without inheriting the configuring shell's PATH.
        node=shutil.which('node') if 'project'in json.loads(Path(target).read_bytes())else None
        runtime=str(Path(node).resolve())if node else '-'
        descriptor=dict(name='janus6',fields=['index'],argv=[sys.executable,'-BS',str(bridge),c.owner,id,gate,runtime],
                        sources=sources,checkpoint_argv=[])
        if flow:
            check('socket'in json.loads(Path(target).read_bytes()),'flow requires a service target')
            exe=str(Path(flow).resolve(strict=True))
            descriptor.update(name='flow7',argv=[exe,'--proposal',c.owner,id,gate],sources=[exe])
    with open(destination,'x')as f:json.dump(descriptor,f)
    return options

if __name__=='__main__':
    try:
        if sys.argv[1]=='configure':result=configure(*sys.argv[2:])
        else:result=dict(status=200,result=handle(*sys.argv[1:]))
        print(json.dumps(result,separators=(',',':')))
    except Exception as e:raise SystemExit(str(e))
