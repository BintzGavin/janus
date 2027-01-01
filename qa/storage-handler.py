import io,json,sys
from pathlib import Path
if sys.argv[1:]==['--installed']:
    from swirlcreative_janus_source.janus_storage_handler import STORAGE_LIMIT,handle_storage_frame,serve_executable_storage
else:
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'sdk'))
    from janus_storage_handler import STORAGE_LIMIT,handle_storage_frame,serve_executable_storage
calls=[]
prior={'state':{'revision':0,'label':'café 東京'},'opaque':{'token':'id','fraction':1.25}}
next_pair={'state':{'revision':1},'meta':{'owner':'original'},'opaque':{'token':'id'}}
def read():
    calls.append('read'); return prior
def commit(p,n):
    calls.append(('commit',p,n)); return p==prior and n==next_pair
def frame(op,args): return json.dumps({'op':op,'args':args},ensure_ascii=False).encode()+b'\n'
def reject(fn):
    try: fn()
    except (ValueError,TypeError,OverflowError,OSError,RecursionError): return
    raise AssertionError('invalid input accepted')
assert json.loads(handle_storage_frame(frame('read',[]),read=read,commit=commit))=={'result':prior}
assert handle_storage_frame(frame('commit',[prior,next_pair]),read=read,commit=commit)==b'{"result":true}\n'
assert handle_storage_frame(frame('commit',[{'state':{}},next_pair]),read=read,commit=commit)==b'{"result":false}\n'
assert calls[1]==('commit',prior,next_pair)
malformed=[b'{"op":"read","args":[]}',b'{"op":"read","args":[]}\r\n',b'{"op":"read","args":[]}\n{}\n',b'{"op":"read","args":[]}\n ',b'\xef\xbb\xbf{"op":"read","args":[]}\n',b'{"op":"\xff","args":[]}\n',b'{"op":"read","op":"commit","args":[]}\n',b'{"op":"read","args":[],"extra":0}\n',b'{"op":"run","args":[]}\n',b'{"op":"read","args":{}}\n',b'{"op":"read","args":[0]}\n',b'{"op":"commit","args":[]}\n',b'{"op":"commit","args":[{},{}]}\n',b'{"op":"commit","args":[{"state":{}},{"state":{}}]}\n',b'{"op":"commit","args":[{"state":{},"meta":null},{"state":{},"meta":{}}]}\n',b'{"op":"commit","args":[{"state":{"x":0,"x":1}},{"state":{},"meta":{}}]}\n',b'{"op":"commit","args":[{"state":{"x":NaN}},{"state":{},"meta":{}}]}\n',b'{"op":"commit","args":[{"state":{"x":1e999}},{"state":{},"meta":{}}]}\n',b'{"op":"commit","args":[{"state":{"x":9007199254740992}},{"state":{},"meta":{}}]}\n',b'{"op":"commit","args":[{"state":{"x":9007199254740992.0}},{"state":{},"meta":{}}]}\n',b'{"op":"commit","args":[{"state":{"x":"\\ud800"}},{"state":{},"meta":{}}]}\n',b'x'*(STORAGE_LIMIT+1)]
before=len(calls)
for x in malformed: reject(lambda x=x:handle_storage_frame(x,read=read,commit=commit))
assert len(calls)==before
for invalid in [None,{}, {'state':[], 'meta':{}},{'state':{},'meta':None},{'state':{'x':float('nan')}},{'state':{'x':2**53}},{'state':{'x':float(2**53)}},{'state':{'x':'\ud800'}},{'state':{'x':'x'*STORAGE_LIMIT}}]:
    reject(lambda invalid=invalid:handle_storage_frame(frame('read',[]),read=lambda:invalid,commit=commit))
for invalid in [1,0,None,'true',{},[]]:
    reject(lambda invalid=invalid:handle_storage_frame(frame('commit',[prior,next_pair]),read=read,commit=lambda p,n:invalid))
out=io.BytesIO();serve_executable_storage(read=read,commit=commit,stdin=io.BytesIO(frame('read',[])),stdout=out)
assert json.loads(out.getvalue())=={'result':prior}
before=len(calls)
for x in [frame('read',[])+b'x',b'x'*(STORAGE_LIMIT+1),b'']:
    out=io.BytesIO();reject(lambda x=x:serve_executable_storage(read=read,commit=commit,stdin=io.BytesIO(x),stdout=out));assert out.getvalue()==b''
assert len(calls)==before
class Short(io.BytesIO):
    def write(self,data): return 1
reject(lambda:serve_executable_storage(read=read,commit=commit,stdin=io.BytesIO(frame('commit',[prior,next_pair])),stdout=Short()))
print(len(malformed),'malformed no-callback requests; invalid reply and EOF/short-write controls PASS')
