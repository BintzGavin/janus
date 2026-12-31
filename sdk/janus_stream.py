"""Retained serial JSONL frontend to the installed SDK. No native dependency."""
import json
import sys
from pathlib import Path

# Only the keyed mutation calls are exposed on this entry point.
METHODS = {
    "state": ("state", (0,)), "history": ("history", (0,)),
    "review": ("review", (2, 3)), "resume": ("resume", (0,)),
    "inspect": ("inspect", (1,)), "recover": ("recover", (3,)),
    "approveKeyed": ("approve_keyed", (3,)), "undoKeyed": ("undo_keyed", (3,)),
}
LIMIT = 1024 * 1024

def unique(pairs):
    obj = dict(pairs)
    if len(pairs) != len(obj):
        raise ValueError("duplicate JSON key")
    return obj

def request(line):
    if len(line) > LIMIT or not line.endswith(b'\n'):
        raise ValueError("expected one complete JSON line up to 1 MiB")
    msg = json.loads(line.decode("utf-8"), object_pairs_hook=unique)
    if type(msg) is not dict or set(msg) != {"op", "args"}:
        raise ValueError("expected op and args")
    op, args = msg["op"], msg["args"]
    if not isinstance(op, str) or op not in METHODS or type(args) is not list:
        raise ValueError("expected a supported operation and an argument array")
    name, arity = METHODS[op]
    if len(args) not in arity:
        raise ValueError("wrong argument count")
    json.dumps(args, allow_nan=False)
    return name, args

def stream(target, expected, client, emit):
    # Pin the descriptor once. Pass the checked object, never reopen by path.
    desc = json.loads(Path(target).read_bytes(), object_pairs_hook=unique)
    if not expected or desc.get("owner") != expected:
        raise ValueError("unexpected target owner")
    with client(desc) as session:
        emit({"ready": True})
        while True:
            line = sys.stdin.buffer.readline(LIMIT + 1)
            if not line:
                return
            name, args = request(line)
            try:
                value = getattr(session, name)(*args)
            except ValueError as exc:
                # A closed session cannot confirm an outcome. Do not consume more input.
                if getattr(session, 'closed', False):
                    raise
                emit({"error": str(exc)})
            else:
                emit({"result": value})
