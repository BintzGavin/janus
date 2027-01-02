"""Explicit resident storage protocol janus.storage-resident/1; no retries."""
import sys
if __package__:
    from .janus_storage_handler import STORAGE_LIMIT, handle_storage_frame
else:
    from janus_storage_handler import STORAGE_LIMIT, handle_storage_frame

_MAX_SEQ=2**53-1
_PREFIX_LIMIT=17

def serve_resident_storage(*,read,commit,stdin=None,stdout=None):
    """Process one bounded sequential request at a time on caller-owned streams.
    A clean between-frame EOF ends the loop. Any invalid input/callback or
    write error terminates the caller's transport, never replays a mutation.
    """
    if not callable(read) or not callable(commit):
        raise ValueError('expected resident storage callbacks')
    stdin=sys.stdin.buffer if stdin is None else stdin
    stdout=sys.stdout.buffer if stdout is None else stdout
    seq=0
    while True:
        raw=stdin.readline(STORAGE_LIMIT+_PREFIX_LIMIT+1)
        if raw==b'':return
        prefix=str(seq).encode('ascii')+b'\t'
        if (type(raw) is not bytes or seq>_MAX_SEQ or len(raw)>STORAGE_LIMIT+len(prefix)
                or not raw.startswith(prefix) or not raw.endswith(b'\n')):
            raise ValueError('invalid resident storage frame or sequence')
        out=handle_storage_frame(raw[len(prefix):],read=read,commit=commit)
        response=prefix+out
        if stdout.write(response)!=len(response):
            raise OSError('short resident storage reply write')
        stdout.flush()
        seq+=1
