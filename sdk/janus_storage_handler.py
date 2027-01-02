"""Strict producer framing for a trusted application's existing storage contract."""
import json, math, sys
STORAGE_LIMIT = 8 * 1024 * 1024
_MAX_INT = 2**53 - 1

def _unique(pairs):
    obj = {}
    for k,v in pairs:
        if k in obj: raise ValueError('duplicate storage JSON key')
        obj[k] = v
    return obj

def _constant(_):
    raise ValueError('invalid storage JSON number')

def _json_value(x):
    t=type(x)
    if x is None or t is bool: return
    if t is int:
        if abs(x)>_MAX_INT: raise ValueError('storage JSON integer exceeds safe range')
        return
    if t is float:
        if not math.isfinite(x): raise ValueError('invalid storage JSON number')
        if x.is_integer() and abs(x)>_MAX_INT: raise ValueError('storage JSON integer exceeds safe range')
        return
    if t is str: x.encode('utf-8'); return
    if t is list:
        for v in x: _json_value(v)
        return
    if t is dict:
        for k,v in x.items():
            if type(k) is not str: raise ValueError('invalid storage JSON key')
            k.encode('utf-8'); _json_value(v)
        return
    raise ValueError('invalid storage JSON value')

def _snapshot(x, require_meta=False):
    if type(x) is not dict or type(x.get('state')) is not dict or (require_meta or 'meta' in x) and type(x.get('meta')) is not dict:
        raise ValueError('invalid storage snapshot')

def _decode_request(frame):
    if type(frame) is not bytes or len(frame)>STORAGE_LIMIT or not frame.endswith(b'\n') or b'\n' in frame[:-1] or b'\r' in frame:
        raise ValueError('invalid storage request frame')
    row=json.loads(frame[:-1].decode('utf-8'),object_pairs_hook=_unique,parse_constant=_constant)
    _json_value(row)
    if type(row) is not dict or set(row)!={'op','args'} or type(row['args']) is not list:
        raise ValueError('invalid storage request envelope')
    op,args=row['op'],row['args']
    if op=='read' and not args:
        return op,args
    if op=='commit' and len(args)==2:
        _snapshot(args[0]); _snapshot(args[1],True)
        return op,args
    raise ValueError('invalid storage operation')

def _encode_reply(op,result):
    if op=='read':
        _snapshot(result)
    elif type(result) is not bool:
        raise ValueError('storage did not confirm CAS result')
    _json_value(result)
    out=json.dumps({'result':result},ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf-8')+b'\n'
    if len(out)>STORAGE_LIMIT: raise ValueError('storage reply exceeds 8 MiB')
    return out

def handle_storage_frame(frame, *, read, commit):
    """One already bounded request body; no I/O, retries or transaction policy."""
    op,args=_decode_request(frame)
    result=read() if op=='read' else commit(*args)
    return _encode_reply(op,result)

async def async_handle_storage_frame(frame, *, read, commit):
    """Await one application-owned read or CAS; transport and auth stay with caller."""
    op,args=_decode_request(frame)
    result=await (read() if op=='read' else commit(*args))
    return _encode_reply(op,result)

def serve_executable_storage(*,read,commit,stdin=None,stdout=None):
    """Read a complete bounded LF frame and EOF before invoking storage."""
    stdin=sys.stdin.buffer if stdin is None else stdin
    stdout=sys.stdout.buffer if stdout is None else stdout
    frame=stdin.readline(STORAGE_LIMIT+1)
    if len(frame)>STORAGE_LIMIT or not frame.endswith(b'\n') or stdin.read(1)!=b'':
        raise ValueError('invalid storage request frame')
    out=handle_storage_frame(frame,read=read,commit=commit)
    if stdout.write(out)!=len(out): raise OSError('short storage reply write')
    stdout.flush()
