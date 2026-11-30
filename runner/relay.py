#!/usr/bin/env python3
"""Inside the harness container (standard library only): expose the egress gate's Unix sockets on loopback TCP.

  relay.py 18080=/run/bench-net/proxy.sock 18081=/run/bench-net/model.sock 8188=/run/bench-net/comfy.sock
          18082=/run/bench-net/voice.sock

Each pair listens on 127.0.0.1:PORT and forwards every connection to the socket. A socket that does not exist is
skipped (that run has no provider, no local model, or no voice server). 18082 is loopback inside this container.
The voice process on the host listens on the Unix socket only. Writes /tmp/bench-relay.ready when listening.
"""
import os
import socket
import sys
import threading


def pipe(a, b):
    def one(src, dst):
        try:
            while True:
                data = src.recv(65536)
                if not data:
                    break
                dst.sendall(data)
        except OSError:
            pass
        finally:
            try:
                dst.shutdown(socket.SHUT_WR)
            except OSError:
                pass
    t = threading.Thread(target=one, args=(b, a), daemon=True)
    t.start()
    one(a, b)
    t.join()
    a.close()
    b.close()


def handle(conn, path):
    up = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        up.connect(path)
    except OSError:
        conn.close()
        up.close()
        return
    pipe(conn, up)


def accept_loop(srv, path):
    while True:
        conn, _ = srv.accept()
        threading.Thread(target=handle, args=(conn, path), daemon=True).start()


def main():
    threads = []
    for arg in sys.argv[1:]:
        port, _, path = arg.partition("=")
        if os.path.exists(path):
            srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            srv.bind(("127.0.0.1", int(port)))
            srv.listen(64)
            t = threading.Thread(target=accept_loop, args=(srv, path), daemon=True)
            t.start()
            threads.append(t)
    open("/tmp/bench-relay.ready", "w").close()
    for t in threads:
        t.join()
    if not threads:
        threading.Event().wait()


if __name__ == "__main__":
    main()
