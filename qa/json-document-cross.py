"""Actual field-guide manifest across Python and Node, durable local JSON CAS."""
import fcntl,json,os,pathlib,subprocess,sys,tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'sdk'),str(ROOT/'examples/files')]
import guides
from janus import bind_json
from janus_document import JSONFileStore
SRC=ROOT/'examples/files'
CHOICES=json.loads((SRC/'choices.json').read_bytes())
def bind(path,create=False):return bind_json(path,guides,contract='field-guides/1',create=create)
def node(path,op,*args,exit=0):
    r=subprocess.run(['node',str(ROOT/'qa/json-document-cross.mjs'),str(path),op,*map(json.dumps,args)],capture_output=True,text=True,timeout=15)
    assert r.returncode==exit,(op,r.returncode,r.stderr,r.stdout)
    if exit:assert not r.stdout;return
    return json.loads(r.stdout)
def fail(fn,match):
    try:fn()
    except ValueError as e:assert match in str(e),e
    else:raise AssertionError('expected rejection: '+match)
def main():
    with tempfile.TemporaryDirectory()as tmp:
        for first in ('node','python'):
            path=pathlib.Path(tmp)/(first+'.json')
            seed=json.loads((SRC/'seed.json').read_bytes());seed['notes']='café 😀'
            path.write_bytes(json.dumps(seed,ensure_ascii=False,indent=2).encode()+b'\r\n')
            if first=='node':
                owner=node(path,'init')['owner'];s=bind(path);assert s.owner==owner
            else:s=bind(path,True)
            start=s.state();assert start['revision']==23
            r=s.review(CHOICES,'score');assert r['winner'] is not None
            assert node(path,'inspect',r['id'])==s.inspect(r['id'])
            i=r['winner'];node(path,'approveKeyed',r['id'],i,'lost-node',exit=17)
            recovered=s.recover(r['id'],'adopt','lost-node')
            assert recovered['state']['queue'][-1]['files']==r['quotes'][i]['steps']
            assert recovered['state']['revision']==24
            assert s.approve_keyed(r['id'],i,'lost-node')['receipt']==recovered['id']
            s.undo_keyed(r['id'],'python-undo','lost-node')
            assert s.state()=={**start,'revision':25}
            r=node(path,'review',CHOICES,'score','max')
            child=subprocess.run([sys.executable,'-BS',__file__,'child',str(path),r['id'],str(r['winner'])],capture_output=True,text=True,timeout=15)
            assert child.returncode==17 and not child.stdout,(child.stdout,child.stderr)
            h=node(path,'inspect',r['id'])
            assert h['adopt']['state']['revision']==26
            assert h['adopt']==s.recover(r['id'],'adopt','lost-python')
            node(path,'undoKeyed',r['id'],'node-undo','lost-python')
            assert s.state()=={**start,'revision':27}
            assert json.loads(path.read_bytes())['notes']==seed['notes']
            # Node and Python must contend on the very same persistent lock inode.
            prior=path.read_bytes();store=JSONFileStore(path);base=store.read()
            lock=str(path)+'.janus.lock'
            with open(lock,'a+b')as f:
                fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
                fail(lambda:s.review(CHOICES,'score'),'file owner busy')
                p=subprocess.run(['node',str(ROOT/'qa/json-document-cross.mjs'),str(path),'review',json.dumps(CHOICES),'"score"','"max"'],capture_output=True,text=True,timeout=15)
                assert p.returncode!=0 and 'file owner busy' in p.stderr,p.stderr
                assert path.read_bytes()==prior
            # Existing Node review commits a changed exact document; stale Python CAS refuses.
            node(path,'review',CHOICES,'score','max')
            current=path.read_bytes()
            assert not store.commit(base,dict(state=base['state'],meta=base['meta']))
            assert path.read_bytes()==current
            fail(lambda:bind(path,True),'already enabled')
            assert sorted(x.name for x in path.parent.glob(path.name+'.*'))==[path.name+'.janus.lock']
            s.close()
        link=pathlib.Path(tmp)/'link.json';link.symlink_to(path)
        fail(lambda:JSONFileStore(link),'regular JSON file')
        hard=pathlib.Path(tmp)/'hard.json';os.link(path,hard)
        fail(lambda:JSONFileStore(path),'regular JSON file')
    print('Native Node/Python field-guide manifest, both enrollments, shared lock, stale CAS, bidirectional lost replies, exact recovery, reversal and Unicode PASS')
if __name__=='__main__':
    if len(sys.argv)>1:
        s=bind(sys.argv[2]);s.approve_keyed(sys.argv[3],int(sys.argv[4]),'lost-python');os._exit(17)
    main()
