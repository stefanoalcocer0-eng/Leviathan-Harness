"""Interrupt a single localhost generation without terminating the model."""
import http.client
import json
import socket
import threading
from contextlib import contextmanager

_guard=threading.Lock()
_current=None

def interrupt():
    with _guard:
        if _current is None:return False
        sock,event=_current
        event.set()
        try:sock.shutdown(socket.SHUT_RDWR)
        except OSError:pass
        return True

@contextmanager
def completion(body,key,stop):
    global _current
    connection=http.client.HTTPConnection('127.0.0.1',17842,timeout=1800)
    interrupted=threading.Event()
    handle=None
    try:
        connection.connect()
        handle=(connection.sock,interrupted)
        with _guard:
            if stop.is_set():raise InterruptedError('Stopped')
            if _current is not None:raise RuntimeError('A local generation is active')
            _current=handle
        connection.request('POST','/v1/chat/completions',json.dumps(body).encode(),
                           {'Authorization':'Bearer '+key,'Content-Type':'application/json'})
        with connection.getresponse() as response:
            if response.status!=200:
                raise RuntimeError(f'Local inference HTTP {response.status}: {response.reason}')
            yield response
    except (OSError,http.client.HTTPException) as err:
        if interrupted.is_set():raise InterruptedError('Generation canceled') from err
        raise
    finally:
        with _guard:
            if _current is handle:_current=None
        connection.close()
    if interrupted.is_set():raise InterruptedError('Generation canceled')
