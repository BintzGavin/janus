"""Compare through either stream, then read the exact approval with the SDK."""
import argparse,json,shutil,subprocess as sp,tempfile,uuid
from contextlib import contextmanager
from pathlib import Path

@contextmanager
def connect(kit,target,owner,native):
    cmd=[kit/'januspipe'] if native=='pipe' else [kit/'janus','stream']
    cmd.extend([target,owner])
    if native=='auto':cmd.append('--prefer-pipe')
    with sp.Popen(cmd,stdin=sp.PIPE,stdout=sp.PIPE,text=True) as p:
        def read():
            line=p.stdout.readline()
            if not line:
                raise RuntimeError('No confirmation. Inspect the same owner before further changes.')
            return json.loads(line)
        def call(op,*args):
            p.stdin.write(json.dumps(dict(op=op,args=args))+'\n')
            p.stdin.flush()
            reply=read()
            if 'error' in reply:raise RuntimeError(reply['error'])
            return reply['result']
        if read()!={'ready':True}:raise RuntimeError('Unexpected greeting')
        yield call
    if p.returncode:raise RuntimeError('Check the original decision before continuing.')

def show(h):
    print('Revision',h['revision'],'recommended',h['winner'])
    for i,q in enumerate(h['quotes']):
        print(i,', '.join(q['steps']),'score',q['score'])

def demo(root,kit,native):
    src=Path(__file__).resolve().parent
    for name in ('guides.mjs','app.json'):shutil.copy(src/name,root/name)
    shutil.copy(src/'seed.json',root/'guides.json')
    target=root/'target.json'
    target.write_bytes(sp.check_output([kit/'janus','app-enable',root/'app.json']))
    pin=json.loads(target.read_bytes())
    owner=pin['owner']
    with sp.Popen([kit/'janus','app-serve',root/'app.json',owner],stdout=sp.PIPE) as service:
        try:
            if json.loads(service.stdout.readline())!=pin:raise RuntimeError('Unexpected owner')
            with connect(kit,target,owner,native) as call:
                show(call('review',json.loads((src/'choices.json').read_bytes()),'score','max'))
                if input('Enter to reduce capacity from 12 to 9 or type quit. '):return
                sp.check_call(['node',src/'correct.mjs',root/'guides.json','9'])
                review=call('resume')
                show(review)
                index=input('Approve 0, 1 or 2. Enter to stop without approval. ')
                if index not in ('0','1','2'):return
                rid,key=review['id'],uuid.uuid4().hex
                print('Temporary review',rid,'approval key',key,flush=True)
                applied=call('approveKeyed',rid,int(index),key)
            with connect(kit,target,owner,False) as call:
                event=call('recover',rid,'adopt',key)
                if event['id']!=applied['receipt']:raise RuntimeError('Different receipt')
                print('Recovered',event['id'],event['state']['queue'])
                if input('Type undo to withdraw this pending batch. ')=='undo':
                    reverse=uuid.uuid4().hex
                    print('Undo key',reverse,flush=True)
                    call('undoKeyed',rid,reverse,key)
                    state=call('recover',rid,'undo',reverse)['state']
                    print('Remaining',state['queue'],'capacity',state['capacity'])
        finally:
            service.terminate()

if __name__=='__main__':
    parser=argparse.ArgumentParser(description='Temporary field-guide review. No files are sent.')
    parser.add_argument('kit',type=Path)
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--pipe',action='store_const',const='pipe',help='Require native Pipe for the first session')
    group.add_argument('--prefer-pipe',dest='pipe',action='store_const',const='auto',help='Select Pipe when possible before opening the first session')
    args=parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:demo(Path(folder),args.kit.resolve(),args.pipe)
