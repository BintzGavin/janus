"""Awaitable trusted local executable storage, existing Janus NDJSON wire."""
import asyncio
import json
import math
import os
import re
import selectors
import signal
import subprocess
import threading
import time

if __package__:
    from .janus_storage_handler import STORAGE_LIMIT, _json_value, _snapshot, _unique, _constant
else:
    from janus_storage_handler import STORAGE_LIMIT, _json_value, _snapshot, _unique, _constant

STDERR_LIMIT = 64 * 1024


def _portable(x):
    # Same portable signed-zero boundary as the Node producer.
    _json_value(x)
    def signed_zero(v):
        if type(v) is float and v == 0 and math.copysign(1, v) < 0:
            raise ValueError('sign-sensitive storage identity must be a string')
        if type(v) is list:
            for item in v:
                signed_zero(item)
        elif type(v) is dict:
            for item in v.values():
                signed_zero(item)
    signed_zero(x)


def _integer(token):
    if token == '-0':
        raise ValueError('sign-sensitive storage identity must be a string')
    return int(token)


def _reply(data):
    if not data.endswith(b'\n') or b'\n' in data[:-1] or b'\r' in data:
        raise ValueError('expected exactly one storage JSON line')
    row = data[:-1].decode('utf-8')
    # A literal result field, no extra envelope members or duplicate keys.
    if not re.match(r'^[ \t]*\{[ \t]*"result"[ \t]*:', row):
        raise ValueError('invalid storage reply envelope')
    parsed = json.loads(row, object_pairs_hook=_unique, parse_constant=_constant, parse_int=_integer)
    if type(parsed) is not dict or set(parsed) != {'result'}:
        raise ValueError('invalid storage reply envelope')
    result = parsed['result']
    _portable(result)
    return result


class ExecutableDocumentStore:
    """One trusted local executable per exchange; direct argv, no shell or retry.

    Awaitable I/O uses a worker thread to supervise bounded nonblocking pipes
    and the direct process. The application owns all transaction semantics.
    """
    def __init__(self, executable, args=(), *, timeout_ms=5000):
        if type(executable) is not str or not os.path.isabs(executable) or '\0' in executable:
            raise ValueError('absolute storage executable required')
        if type(args) not in (tuple, list) or any(type(x) is not str or '\0' in x for x in args):
            raise ValueError('expected storage argv strings')
        if type(timeout_ms) is not int or not 1 <= timeout_ms <= 60000:
            raise ValueError('invalid storage deadline')
        self._argv = (executable, *args)
        self._timeout = timeout_ms / 1000

    def _exchange_blocking(self, payload, cancelled, deadline):
        if time.monotonic() >= deadline:
            raise TimeoutError('storage deadline exceeded')
        if cancelled.is_set():
            raise InterruptedError('storage exchange cancelled')
        try:
            proc = subprocess.Popen(self._argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    env={'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8'}, start_new_session=True)
        except OSError:
            raise OSError('storage executable failed to start') from None
        pipes = (proc.stdin, proc.stdout, proc.stderr)
        output = bytearray()
        errsize = offset = 0
        completed = False
        def budget():
            if cancelled.is_set():
                raise InterruptedError('storage exchange cancelled')
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError('storage deadline exceeded')
            return min(left, 0.05)
        try:
            with selectors.DefaultSelector() as sel:
                for stream, event, kind in zip(pipes, (selectors.EVENT_WRITE, selectors.EVENT_READ, selectors.EVENT_READ),
                                               ('request', 'response', 'diagnostics')):
                    os.set_blocking(stream.fileno(), False)
                    sel.register(stream, event, kind)
                while sel.get_map():
                    for key, _ in sel.select(budget()):
                        stream, kind = key.fileobj, key.data
                        try:
                            if kind == 'request':
                                n = os.write(stream.fileno(), payload[offset:offset + 65536])
                                offset += n
                                if offset == len(payload):
                                    sel.unregister(stream)
                                    stream.close()
                            else:
                                chunk = os.read(stream.fileno(), 65536)
                                if not chunk:
                                    sel.unregister(stream)
                                    stream.close()
                                elif kind == 'response':
                                    if len(output) + len(chunk) > STORAGE_LIMIT:
                                        raise ValueError('storage reply exceeds 8 MiB')
                                    output.extend(chunk)
                                else:
                                    errsize += len(chunk)
                                    if errsize > STDERR_LIMIT:
                                        raise ValueError('storage diagnostics exceed 64 KiB')
                        except BlockingIOError:
                            continue
                        except BrokenPipeError:
                            raise OSError('storage request delivery failed') from None
                while proc.poll() is None:
                    try:
                        proc.wait(timeout=budget())
                    except subprocess.TimeoutExpired:
                        continue
                budget()
                if proc.returncode != 0:
                    raise OSError('storage executable did not confirm completion')
                completed = True
            # A clean exit is necessary, but never sufficient for an ACK.
            return _reply(output)
        finally:
            if not completed:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            for stream in pipes:
                stream.close()
            proc.wait()

    async def _exchange(self, op, args):
        request = {'op': op, 'args': args}
        _portable(request)
        payload = json.dumps(request, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8') + b'\n'
        if len(payload) > STORAGE_LIMIT:
            raise ValueError('storage request exceeds 8 MiB')
        cancelled = threading.Event()
        worker = asyncio.create_task(asyncio.to_thread(self._exchange_blocking, payload, cancelled, time.monotonic() + self._timeout))
        try:
            return await asyncio.shield(worker)
        except asyncio.CancelledError:
            cancelled.set()
            # A cancelled wait must not leave an unobserved worker exception.
            # The worker owns cleanup even if a second cancellation interrupts this wait.
            def observe(task):
                if not task.cancelled():
                    task.exception()
            worker.add_done_callback(observe)
            try:
                await asyncio.shield(worker)
            except Exception:
                pass
            raise

    async def read(self):
        result = await self._exchange('read', [])
        _snapshot(result)
        return result

    async def commit(self, prior, next):
        _snapshot(prior)
        _snapshot(next, True)
        result = await self._exchange('commit', [prior, next])
        if type(result) is not bool:
            raise ValueError('storage did not confirm CAS result')
        return result
