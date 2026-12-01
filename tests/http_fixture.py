"""Loopback HTTP test support independent of the training models and scientific stack."""
from contextlib import contextmanager
from http.client import HTTPConnection
import json
import socket
from threading import Thread
import time

import uvicorn


@contextmanager
def local_server(app):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(('127.0.0.1', 0))
        server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=0, log_level='error', access_log=False))
        thread = Thread(target=server.run, kwargs={'sockets': [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 15
            while not server.started:
                if not thread.is_alive() or time.monotonic() >= deadline:
                    raise RuntimeError('Loopback API did not start')
                time.sleep(0.01)
            yield sock.getsockname()[1]
        finally:
            server.should_exit = True
            thread.join(15)


def request(port, path):
    connection = HTTPConnection('127.0.0.1', port, timeout=180)
    try:
        connection.request('GET', path)
        response = connection.getresponse()
        body = response.read()
        return response.status, json.loads(body) if 'json' in response.headers.get('content-type', '') else body
    finally:
        connection.close()
