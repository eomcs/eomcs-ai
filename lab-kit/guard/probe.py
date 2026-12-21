"""바깥에서 막는 방법이 이 컴퓨터에서 정말 듣는지 본다. 192.0.2.1은 설명서용으로 비워 둔 주소라 아무 데도 닿지 않는다."""
import errno
import socket

with socket.create_server(("127.0.0.1", 0)) as server:
    try:
        socket.create_connection(server.getsockname(), timeout=2).close()
        local = "local-ok"
    except OSError:
        local = "local-blocked"
try:
    socket.create_connection(("192.0.2.1", 443), timeout=2).close()
    outside = "outside-open"
except OSError as e:
    blocked = {errno.ENETUNREACH, errno.EPERM, errno.EACCES}
    outside = "outside-blocked" if e.errno in blocked else "outside-open"
print(local, outside)
