"""Tests of how the tests against WPT's server pick its ports (webapi_test.py), which it binds some time after they are picked: nothing
else on the machine has one by then, neither a connection that a program makes nor another run beside.

    ports_test.py
"""

import os
import socket
import sys

FAILURES = []


def check(condition, what):
    if condition:
        print(f"ok   {what}")
    else:
        FAILURES.append(what)
        print(f"FAIL {what}")


def main():
    sys.dont_write_bytecode = True
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from webapi_test import reserve_ports

    # As many as these are would share some, were they not reserved.
    runs = [reserve_ports(12) for _ in range(80)]
    ports = [port for picked, _ in runs for port in picked]
    check(len(set(ports)) == len(ports) == 960, "runs side by side have no port in common")
    # The kernel's own choices for connections, which a port that a server is yet to bind must not be among.
    chosen = set()
    with socket.create_server(("127.0.0.1", 0), backlog=400) as listener:
        clients = [socket.create_connection(listener.getsockname()) for _ in range(300)]
        chosen = {client.getsockname()[1] for client in clients}
        with open("/proc/sys/net/ipv4/ip_local_port_range", encoding="ascii") as source:
            low, high = map(int, source.read().split())
        check(all(low <= port <= high for port in chosen) and not any(low <= port <= high for port in ports),
              "no connection is given one of them")
        for client in clients:
            client.close()
        taken, free = listener.getsockname()[1], ports[0]
        for _, held in runs:
            for name in held:
                name.close()
        check(reserve_ports(1, among=[taken, free])[0] == [free], "a port that something listens on is passed over, and one that was given back is not")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
