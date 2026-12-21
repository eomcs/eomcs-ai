"""확인 도구가 테스트를 돌릴 때 파이썬마다 저절로 읽히는 파일. 외부 통신을 보내기 전에 막고 적어 둔다.

같은 컴퓨터 안(127.0.0.1)의 통신은 허용한다. 감사 훅(sys.addaudithook)은 한번 걸면 풀 수 없다.
테스트가 띄운 파이썬에도 걸리지만, 파이썬이 아닌 프로그램(curl 등)에는 걸리지 않는다. 그쪽은 lab.py가 바깥에서 막는다.
"""
import ipaddress
import os
import socket
import sys

_LOG = os.environ.get("LABKIT_NET_LOG")
_LOCAL_NAMES = {"", "localhost", "ip6-localhost", socket.gethostname().lower()}


class ExternalNetworkBlocked(OSError):
    """외부 통신을 보내기 전에 막았다."""


def _is_local(host) -> bool:
    if host is None:
        return True
    if isinstance(host, (bytes, bytearray)):
        host = host.decode("ascii", "replace")
    host = str(host).split("%")[0].lower()
    if host in _LOCAL_NAMES:
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    address = getattr(address, "ipv4_mapped", None) or address
    return address.is_loopback or address.is_unspecified


def _hook(event: str, args: tuple) -> None:
    if not event.startswith("socket."):
        return
    if event in ("socket.connect", "socket.sendto", "socket.sendmsg"):
        address = args[1] if len(args) > 1 else None
        if not isinstance(address, tuple):  # 유닉스 소켓이거나 이미 연결한 소켓
            return
        host, where = address[0], ":".join(map(str, address[:2]))
    elif event in ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"):
        host = args[0]
        where = host.decode("ascii", "replace") if isinstance(host, bytes) else str(host)
    else:
        return
    if _is_local(host):
        return
    try:
        with open(_LOG, "a", encoding="utf-8") as f:
            test = os.environ.get("PYTEST_CURRENT_TEST", "테스트 밖(불러오는 중)").split(" (")[0]
            f.write(f"{where}\t{test}\n")
    except OSError:
        pass
    raise ExternalNetworkBlocked(f"확인 도구가 외부 통신을 보내기 전에 막았다: {where}")


if _LOG:
    sys.addaudithook(_hook)
