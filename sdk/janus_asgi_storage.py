"""ASGI HTTP route for an application-owned Janus storage adapter.

No listener, implicit authority, storage transaction, or retries. Mount only
on an HTTP route; the application remains responsible for authorization and CAS.
"""
import asyncio
import re
from dataclasses import dataclass

if __package__:
    from .janus_storage_handler import STORAGE_LIMIT, async_handle_storage_frame
else:
    from janus_storage_handler import STORAGE_LIMIT, async_handle_storage_frame


@dataclass(frozen=True, slots=True)
class StorageAuthorization:
    """HTTP metadata, not a body reader. Header bytes preserve duplicates."""
    method: str
    path: str
    root_path: str
    query_string: bytes
    scheme: str
    headers: tuple[tuple[bytes, bytes], ...]


class _IngressError(Exception):
    def __init__(self, status):
        self.status = status


class _Disconnected(Exception):
    pass


def _header(headers, name):
    values = [v for k, v in headers if k == name]
    if len(values) > 1:
        raise _IngressError(400)
    return values[0] if values else None


_MEDIA = re.compile(rb'application/x-ndjson(?:\s*;\s*charset\s*=\s*(?:utf-8|"utf-8"))?', re.I)


def _length(headers):
    raw = _header(headers, b'content-length')
    if raw is None:
        return None
    if re.fullmatch(rb'0|[1-9][0-9]*', raw) is None:
        raise _IngressError(400)
    if len(raw) > 7 or int(raw) > STORAGE_LIMIT:
        raise _IngressError(413)
    if _header(headers, b'transfer-encoding') is not None:
        raise _IngressError(400)
    return int(raw)


async def _send(send, status, body=b''):
    headers = [(b'cache-control', b'no-store'), (b'content-length', str(len(body)).encode('ascii'))]
    if status == 200:
        headers.append((b'content-type', b'application/x-ndjson'))
    elif status == 405:
        headers.append((b'allow', b'POST'))
    # Do not turn a failed response write into a definite negative CAS.
    await send({'type': 'http.response.start', 'status': status, 'headers': headers})
    await send({'type': 'http.response.body', 'body': body, 'more_body': False})


class ASGIStorageHandler:
    """Caller authorizes metadata and returns an awaitable storage object or None.

    input_timeout_ms covers authorization and complete request-body ingress.
    It does not impose a deadline on, cancel, shield, or retry application CAS.
    """
    def __init__(self, authorize, *, input_timeout_ms=5000):
        if not callable(authorize) or type(input_timeout_ms) is not int or not 1 <= input_timeout_ms <= 60000:
            raise ValueError('expected storage authorizer and input deadline')
        self._authorize = authorize
        self._timeout = input_timeout_ms / 1000

    async def __call__(self, scope, receive, send):
        if scope.get('type') != 'http':
            raise ValueError('mount ASGIStorageHandler on an HTTP route')
        if scope.get('method') != 'POST':
            return await _send(send, 405)
        try:
            headers = tuple((k.lower(), v) for k, v in scope.get('headers', ()))
            media = _header(headers, b'content-type')
            encoding = _header(headers, b'content-encoding')
            if media is None or not _MEDIA.fullmatch(media.strip()) or (
                encoding is not None and encoding.strip().lower() != b'identity'
            ):
                raise _IngressError(415)
            length = _length(headers)
        except _IngressError as e:
            return await _send(send, e.status)
        except (TypeError, ValueError, AttributeError):
            return await _send(send, 400)

        loop = asyncio.get_running_loop()
        deadline = loop.time() + self._timeout
        def live():
            if loop.time() >= deadline:
                raise _IngressError(408)

        receiving = False
        timeout = asyncio.timeout_at(deadline)
        try:
            async with timeout:
                context = StorageAuthorization('POST', scope['path'], scope.get('root_path', ''),
                                               scope.get('query_string', b''), scope.get('scheme', 'http'), headers)
                storage = await self._authorize(context)
                live()
                if storage is None:
                    raise _IngressError(403)
                if not callable(getattr(storage, 'read', None)) or not callable(getattr(storage, 'commit', None)):
                    raise _IngressError(503)
                receiving = True
                frame = bytearray()
                while True:
                    message = await receive()
                    live()
                    if message.get('type') == 'http.disconnect':
                        raise _Disconnected()
                    if message.get('type') != 'http.request':
                        raise _IngressError(400)
                    chunk = message.get('body', b'')
                    more = message.get('more_body', False)
                    if type(chunk) is not bytes or type(more) is not bool:
                        raise _IngressError(400)
                    size = len(frame) + len(chunk)
                    if size > STORAGE_LIMIT:
                        raise _IngressError(413)
                    if length is not None and size > length:
                        raise _IngressError(400)
                    frame.extend(chunk)
                    if not more:
                        break
                if length is not None and len(frame) != length:
                    raise _IngressError(400)
                live()
        except _Disconnected:
            return
        except TimeoutError:
            return await _send(send, 408 if timeout.expired() or loop.time() >= deadline else (400 if receiving else 503))
        except _IngressError as e:
            return await _send(send, e.status)
        except Exception:
            return await _send(send, 400 if receiving else 503)

        # After the complete input, watch the ASGI disconnect event while the
        # app runs. Never cancel or retry the CAS simply because its peer left.
        disconnected = False
        async def watch():
            nonlocal disconnected
            try:
                # There should be no further body event after more_body=False.
                await receive()
                disconnected = True
            except asyncio.CancelledError:
                raise
            except Exception:
                disconnected = True
        watcher = asyncio.create_task(watch())
        dispatched = False
        def before_dispatch():
            nonlocal dispatched
            if disconnected:
                raise _Disconnected()
            dispatched = True
        async def read():
            before_dispatch()
            return await storage.read()
        async def commit(prior, next):
            before_dispatch()
            return await storage.commit(prior, next)
        try:
            # Observe a disconnect already queued by the server before dispatch.
            await asyncio.sleep(0)
            try:
                reply = await async_handle_storage_frame(bytes(frame), read=read, commit=commit)
            except _Disconnected:
                return
            except Exception:
                if not disconnected:
                    await _send(send, 503 if dispatched else 400)
                return
            if not disconnected:
                await _send(send, 200, reply)
        finally:
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)
