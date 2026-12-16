"""Check Django and PostgreSQL through the same Unix socket used by ingress."""

import http.client
import socket


with socket.socket(socket.AF_UNIX) as connection:
    connection.settimeout(3)
    connection.connect("/run/ekopen-demo/web.sock")
    connection.sendall(b"GET /healthz HTTP/1.0\r\nHost: localhost\r\n\r\n")
    response = http.client.HTTPResponse(connection)
    response.begin()
    if response.status != 200 or response.read() != b"ok":
        raise SystemExit(1)
