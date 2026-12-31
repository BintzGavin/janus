"""Link Handoff 1. Trusted local directory, one leased Session at a time."""
import hashlib, json, os, uuid
from pathlib import Path

MAX = 2**53 - 1
LIMIT = 1024 * 1024

def _check(test, message="invalid handoff"):
    if not test:
        raise ValueError(message)

def _num(n):
    return type(n) is int and 0 <= n <= MAX

def _clean(x, level=0):
    _check(level <= 48)
    if x is None or type(x) is bool or type(x) is int and abs(x) <= MAX:
        return x
    if type(x) is str:
        x.encode("utf-8")
        return x
    if type(x) is list:
        return [_clean(t, level+1) for t in x]
    _check(type(x) is dict and all(type(k) is str and k.isascii() for k in x))
    return {k:_clean(x[k], level+1) for k in sorted(x)}

def _raw(x):
    data = json.dumps(_clean(x), ensure_ascii=True, separators=(",",":")).encode()
    _check(len(data) <= LIMIT, "handoff too large")
    return data

def _hash(x):
    return hashlib.sha256(_raw(x)).hexdigest()

