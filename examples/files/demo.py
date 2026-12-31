"""Guided demonstration on a disposable copy. No files are delivered."""
import json,subprocess as sp,sys,tempfile,shutil
from pathlib import Path
kit=Path(sys.argv[1]).resolve()
sys.path.insert(0,str(kit))
import janus
src=Path(__file__).resolve().parent
def show(h):
    print('Revision',h['revision'],'review',h['id'])
    for i,q in enumerate(h['quotes']):print(i,q['steps'],'score',q['score'])
def demo(root):
    file=root/'guides.json'
    target=root/'target.json'
    spec=root/'app.json'
    shutil.copy(src/'seed.json',file)
    shutil.copy(src/'guides.mjs',root/'guides.mjs')
    shutil.copy(src/'app.json',spec)
    target.write_bytes(sp.check_output([kit/'janus','app-enable',spec]))
    pin=json.loads(target.read_text())
    server=sp.Popen([kit/'janus','app-serve',spec,pin['owner']],stdout=sp.PIPE)
    try:
        if json.loads(server.stdout.readline())!=pin:raise ValueError('unexpected owner')
        with janus.client(target)as c:
            first=c.review(json.loads((src/'choices.json').read_text()),'score')
            show(first)
            if input('Press Enter to reduce capacity from 12 to 9, or type quit. '):return
            sp.check_call(['node',src/'correct.mjs',file,'9'])
            fresh=c.resume()
            show(fresh)
            index=input('Choose a number or press Enter to leave the review open. ')
            if not index:return
            if index not in ('0','1','2'):raise ValueError('invalid choice')
            saved=c.approve(fresh['id'],int(index))
            if saved['changed']:print('Changed again. Review before choosing.');return
        with janus.client(target)as c:
            print('Recovered',c.inspect(saved['id'])['receipt'],'queue',c.state()['queue'])
            if input('Type undo to withdraw the new manifest. ')=='undo':
                c.undo(saved['id'])
                print('Capacity',c.state()['capacity'],'remaining',c.state()['queue'])
    finally:
        server.terminate();server.wait();server.stdout.close()
with tempfile.TemporaryDirectory()as d:demo(Path(d))
