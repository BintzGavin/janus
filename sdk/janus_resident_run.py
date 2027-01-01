"""Opt-in trusted local Linux native app runner over existing keyed JSONL stream."""
import argparse,json,os,select,signal,subprocess,sys,time
from pathlib import Path
if __package__:
    from .janus_stream import LIMIT,request,unique
else:
    from janus_stream import LIMIT,request,unique
DEADLINE=5.0
READY=b'{"ready":true}\n'
REPLY_LIMIT=LIMIT-len(READY)
MINIMAL_ENV={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8'}
def remaining(end):
    if end is None:return None
    delta=end-time.monotonic()
    if delta<=0:raise TimeoutError('exchange deadline')
    return delta
class Frames:
    def __init__(self,file):
        self.fd=file.fileno();self.buffer=bytearray();os.set_blocking(self.fd,False)
    def get(self,limit,end=None,*,frame_deadline=False):
        while True:
            n=self.buffer.find(b'\n')
            if n>=0:
                if n+1>limit:raise ValueError('frame exceeds limit')
                row=bytes(self.buffer[:n+1]);del self.buffer[:n+1]
                if self.buffer:raise ValueError('unsolicited or pipelined frame')
                return row
            if len(self.buffer)>=limit:raise ValueError('frame exceeds limit')
            if not select.select([self.fd],[],[],remaining(end))[0]:raise TimeoutError('exchange deadline')
            try:chunk=os.read(self.fd,min(65536,limit+1-len(self.buffer)))
            except BlockingIOError:continue
            if not chunk:
                if self.buffer:raise ValueError('incomplete frame')
                return None
            if end is None and frame_deadline:end=time.monotonic()+DEADLINE
            self.buffer.extend(chunk)
def send(file,data,end):
    fd=file.fileno();os.set_blocking(fd,False);pending=memoryview(data)
    while pending:
        if not select.select([],[fd],[],remaining(end))[1]:raise TimeoutError('exchange deadline')
        try:n=os.write(fd,pending)
        except BlockingIOError:continue
        if n<=0:raise BrokenPipeError('write failed')
        pending=pending[n:]
def response(row):
    if row is None:raise ValueError('reply unavailable')
    value=json.loads(row.decode('utf-8'),object_pairs_hook=unique)
    if type(value)is not dict or (set(value)!={'result'} and not(set(value)=={'error'} and type(value['error'])is str)):
        raise ValueError('unexpected reply envelope')
    json.dumps(value,allow_nan=False)
    return row
def spawn(argv,env=None):
    return subprocess.Popen(argv,stdin=subprocess.PIPE,stdout=subprocess.PIPE,env=env,start_new_session=True)
def kill(child):
    if child is None:return
    if child.poll() is None:
        try:os.killpg(child.pid,signal.SIGKILL)
        except ProcessLookupError:pass
    for s in (child.stdin,child.stdout):
        if s and not s.closed:s.close()
    try:child.wait(timeout=DEADLINE)
    except subprocess.TimeoutExpired:pass
class Termination:
    def __init__(self):self.pending=False;self.deferred=False
    def handle(self,signum,frame):
        self.pending=True
        if not self.deferred:
            signal.signal(signal.SIGTERM,signal.SIG_IGN)
            raise KeyboardInterrupt
    def check(self):
        if self.pending:
            signal.signal(signal.SIGTERM,signal.SIG_IGN)
            raise KeyboardInterrupt
def run(launcher,target,owner,program,args,termination=None):
    for path in (launcher,target,program):
        if not Path(path).is_absolute():raise ValueError('absolute launcher, target and program required')
    if not owner:raise ValueError('original owner required')
    stream=app=None
    try:
        if termination:termination.deferred=True
        try:stream=spawn([launcher,'stream',target,owner],MINIMAL_ENV)
        finally:
            if termination:termination.deferred=False
        if termination:termination.check()
        replies=Frames(stream.stdout)
        if replies.get(REPLY_LIMIT,time.monotonic()+DEADLINE)!=READY:raise ValueError('stream did not confirm original owner')
        if termination:termination.deferred=True
        try:app=spawn([program,target,owner,*args])
        finally:
            if termination:termination.deferred=False
        if termination:termination.check()
        calls=Frames(app.stdout)
        send(app.stdin,READY,time.monotonic()+DEADLINE)
        while True:
            raw=calls.get(LIMIT,frame_deadline=True)
            if raw is None:break
            request(raw)
            if select.select([replies.fd],[],[],0)[0]:raise ValueError('unsolicited or closed stream')
            end=time.monotonic()+DEADLINE
            send(stream.stdin,raw,end)
            send(app.stdin,response(replies.get(REPLY_LIMIT,end)),end)
        app.stdin.close();stream.stdin.close()
        app_status=app.wait(timeout=DEADLINE)
        end=time.monotonic()+DEADLINE
        if replies.get(REPLY_LIMIT,end)is not None:raise ValueError('unsolicited trailing stream output')
        if stream.wait(timeout=remaining(end)):raise ValueError('stream exited unsuccessfully')
        app.stdout.close();stream.stdout.close()
        return app_status
    except BaseException:
        if termination:termination.deferred=True
        kill(app);kill(stream);raise
def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('launcher');p.add_argument('target');p.add_argument('owner');p.add_argument('program');p.add_argument('args',nargs=argparse.REMAINDER)
    a=p.parse_args(argv);termination=Termination();previous=signal.signal(signal.SIGTERM,termination.handle)
    try:return run(a.launcher,a.target,a.owner,a.program,a.args,termination)
    except (OSError,ValueError,TimeoutError,RecursionError,subprocess.SubprocessError,KeyboardInterrupt):
        print('Unconfirmed resident Janus session; stop writing and inspect/recover on the original owner. No retry.',file=sys.stderr)
        return 2
    finally:signal.signal(signal.SIGTERM,previous)
def stream_main():
    """Installed wheel launcher for fixed stream command only."""
    if len(sys.argv)!=4 or sys.argv[1]!='stream':
        print('Expected stream TARGET ORIGINAL_PINNED_OWNER',file=sys.stderr);return 2
    if __package__:
        from .janus import cli
    else:
        from janus import cli
    try:cli(*sys.argv[1:])
    except Exception as exc:print(str(exc),file=sys.stderr);return 2
    return 0
if __name__=='__main__':sys.exit(main())
