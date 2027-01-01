"""Awaitable trusted HTTP storage consumer, existing Janus NDJSON wire."""
import asyncio
import http.client
import json
import os
import re
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit
if __package__:
    from .janus_executable_store import _portable, _reply
    from .janus_storage_handler import STORAGE_LIMIT, _snapshot
else:
    from janus_executable_store import _portable, _reply
    from janus_storage_handler import STORAGE_LIMIT, _snapshot

_MEDIA = 'application/x-ndjson'
_RESERVED = {'host','content-length','transfer-encoding','connection','upgrade','proxy-authorization','proxy-connection'}


class _Exchange:
    """One connected socket; cancellation closes it without waiting for DNS."""
    def __init__(self, deadline):
        self.deadline = deadline
        self.lock = threading.Lock()
        self.socket = None
        self.aborted = False

    def budget(self):
        with self.lock:
            if self.aborted:
                raise TimeoutError('storage HTTP exchange ended')
            left = self.deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError('storage HTTP deadline exceeded')
        return left

    def register(self, sock):
        with self.lock:
            if self.aborted or time.monotonic() >= self.deadline:
                sock.close()
                raise TimeoutError('storage HTTP deadline exceeded')
            self.socket = sock

    def abort(self):
        with self.lock:
            self.aborted = True
            sock, self.socket = self.socket, None
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            sock.close()

    def connect(self, host, port, context):
        self.budget()
        # DNS can outlive a cancelled executor call; budget is rechecked
        # before any TCP attempt and again before issuing the HTTP request.
        addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        for family, kind, protocol, _, address in addresses:
            self.budget()
            sock = socket.socket(family, kind, protocol)
            try:
                self.register(sock)
                sock.settimeout(self.budget())
                sock.connect(address)
            except OSError:
                sock.close()
                self.budget()
                continue
            if context is not None:
                try:
                    # Register the TLS socket before the blocking handshake,
                    # so the caller can shut it down on cancellation/deadline.
                    sock = context.wrap_socket(sock, server_hostname=host, do_handshake_on_connect=False)
                    self.register(sock)
                    sock.settimeout(self.budget())
                    sock.do_handshake()
                except BaseException:
                    sock.close()
                    raise
            self.budget()
            return sock
        raise OSError('storage HTTP connection failed')


def _strict_chunked(response, exchange):
    """Read plain chunk framing; http.client accepts some malformed framing."""
    fp = response.fp
    result = bytearray()

    def exact(n):
        out = bytearray()
        while len(out) < n:
            exchange.budget()
            piece = fp.read(min(65536, n - len(out)))
            if not piece:
                raise ValueError('incomplete storage HTTP chunk')
            out.extend(piece)
        return out

    while True:
        exchange.budget()
        line = fp.readline(64)
        if not re.fullmatch(rb'[0-9A-Fa-f]+\r\n', line):
            raise ValueError('invalid storage HTTP chunk size')
        n = int(line[:-2], 16)
        if n == 0:
            if exact(2) != b'\r\n':
                raise ValueError('invalid storage HTTP final chunk')
            return result
        if n > STORAGE_LIMIT - len(result):
            raise ValueError('storage reply exceeds 8 MiB')
        result.extend(exact(n))
        if exact(2) != b'\r\n':
            raise ValueError('invalid storage HTTP chunk terminator')


class HttpDocumentStore:
    """A trusted app endpoint; one POST, no redirect, retry or implicit auth."""
    def __init__(self, endpoint, *, headers=None, timeout_ms=5000, ca_file=None):
        try:
            if type(endpoint) is not str or any(not 33 <= ord(c) <= 126 for c in endpoint) or '\\' in endpoint or '#' in endpoint:
                raise ValueError()
            target = urlsplit(endpoint)
            host = target.hostname
            port = target.port
            if not host or port == 0 or target.username is not None or target.password is not None or target.scheme not in ('https','http'):
                raise ValueError()
            if target.scheme == 'http' and host not in ('127.0.0.1','::1'):
                raise ValueError()
        except (ValueError, UnicodeError):
            raise ValueError('expected trusted HTTPS endpoint or literal loopback HTTP') from None
        if type(timeout_ms) is not int or not 1 <= timeout_ms <= 60000:
            raise ValueError('invalid storage deadline')
        if headers is None:
            headers = {}
        if type(headers) is not dict:
            raise ValueError('invalid storage headers')
        snapshot = {}
        for name,value in headers.items():
            if (type(name) is not str or not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", name)
                    or type(value) is not str or any(ord(c)<32 and c!='\t' or ord(c)>126 for c in value)):
                raise ValueError('invalid storage headers')
            name = name.lower()
            if name in _RESERVED or name in snapshot:
                raise ValueError('unsupported transport header')
            snapshot[name] = value
        snapshot.update({'content-type':_MEDIA,'accept':_MEDIA,'accept-encoding':'identity','connection':'close'})
        if ca_file is not None and (target.scheme!='https' or type(ca_file)is not str or not os.path.isabs(ca_file)):
            raise ValueError('expected absolute HTTPS CA file')
        try:
            context = ssl.create_default_context(cafile=ca_file) if target.scheme=='https' else None
        except (OSError,ValueError):
            raise ValueError('invalid HTTPS trust configuration') from None
        self._context=context
        self._host,self._port=host,port if port is not None else (443 if context is not None else 80)
        self._path=(target.path or '/')+('?' + target.query if target.query else '')
        self._headers=snapshot
        self._timeout=timeout_ms/1000

    def _blocking(self, payload, exchange):
        conn = http.client.HTTPConnection(self._host,self._port)
        response = None
        try:
            conn.auto_open = 0  # never silently create a second connection
            conn.sock=exchange.connect(self._host,self._port,self._context)
            conn.sock.settimeout(exchange.budget())
            conn.request('POST',self._path,body=payload,headers=self._headers)
            conn.sock.settimeout(exchange.budget())
            response=conn.getresponse()
            exchange.budget()
            if response.status!=200:
                raise ValueError('storage HTTP response was not 200')
            types=response.headers.get_all('Content-Type') or []
            enc=response.headers.get_all('Content-Encoding') or []
            lengths=response.headers.get_all('Content-Length') or []
            transfer=response.headers.get_all('Transfer-Encoding') or []
            if len(types)!=1 or types[0].split(';',1)[0].strip().lower()!=_MEDIA:
                raise ValueError('invalid storage HTTP content type')
            if enc and (len(enc)!=1 or enc[0].strip().lower()!='identity'):
                raise ValueError('unsupported storage HTTP content encoding')
            if len(lengths)>1 or (lengths and transfer) or (transfer and (len(transfer)!=1 or transfer[0].strip().lower()!='chunked')):
                raise ValueError('invalid storage HTTP framing')
            if lengths:
                if not re.fullmatch(r'[0-9]+',lengths[0].strip()):
                    raise ValueError('invalid storage HTTP framing')
                if int(lengths[0])>STORAGE_LIMIT:
                    raise ValueError('storage reply exceeds 8 MiB')
            if transfer:
                result=_strict_chunked(response,exchange)
            else:
                result=bytearray()
                while True:
                    exchange.budget()
                    chunk=response.read(min(65536,STORAGE_LIMIT+1-len(result)))
                    if not chunk:
                        break
                    result.extend(chunk)
                    if len(result)>STORAGE_LIMIT:
                        raise ValueError('storage reply exceeds 8 MiB')
                if response.length not in (None,0):
                    raise ValueError('incomplete storage HTTP response')
            exchange.budget()
            try:
                return _reply(result)
            except (ValueError,UnicodeError,RecursionError):
                raise ValueError('invalid storage HTTP reply') from None
        except TimeoutError:
            raise TimeoutError('storage HTTP deadline exceeded') from None
        except (OSError,http.client.HTTPException):
            raise OSError('storage HTTP request or response failed') from None
        finally:
            if response is not None:
                response.close()
            conn.close()
            exchange.abort()

    async def _exchange(self,op,args):
        row={'op':op,'args':args}
        _portable(row)
        payload=json.dumps(row,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf-8')+b'\n'
        if len(payload)>STORAGE_LIMIT:
            raise ValueError('storage request exceeds 8 MiB')
        exchange=_Exchange(time.monotonic()+self._timeout)
        worker=asyncio.create_task(asyncio.to_thread(self._blocking,payload,exchange))
        def observe(task):
            if not task.cancelled():
                task.exception()
        try:
            return await asyncio.wait_for(asyncio.shield(worker),timeout=self._timeout)
        except asyncio.CancelledError:
            exchange.abort()
            worker.add_done_callback(observe)
            raise
        except TimeoutError:
            exchange.abort()
            worker.add_done_callback(observe)
            raise TimeoutError('storage HTTP deadline exceeded') from None

    async def read(self):
        result=await self._exchange('read',[])
        _snapshot(result)
        return result

    async def commit(self,prior,next):
        _snapshot(prior)
        _snapshot(next,True)
        result=await self._exchange('commit',[prior,next])
        if type(result)is not bool:
            raise ValueError('storage did not confirm CAS result')
        return result
