"""Independent multicast client for the extracted Windows product rehearsal."""
import io
from pathlib import Path
import socket
import sys
import threading
from urllib.parse import urlsplit

import qrcode
from zeroconf import IPVersion, ServiceBrowser, ServiceListener, Zeroconf


def verify(session, ip):
    primary = (session / "listen-url").read_text(encoding="ascii").strip()
    endpoint = urlsplit(primary)
    host = socket.gethostname().split(".", 1)[0]
    assert endpoint.hostname == host.lower() + ".local", "Expected this PC's .local link"
    for name, payload in (("qr.png", primary), ("qr-public.png", primary.partition("?")[0])):
        expected = io.BytesIO()
        qrcode.make(payload).save(expected, format="PNG")
        assert (session / name).read_bytes() == expected.getvalue(), f"Incorrect {name} payload"

    # A new process, socket and empty DNS cache. A numeric HTTP request or a
    # hosts-file entry cannot satisfy the PTR, SRV and A checks below.
    found = threading.Event()
    kind = "_http._tcp.local."
    instance = f"OBS LAN Interpreter ({host[:42]}).{kind}"

    class Listener(ServiceListener):
        def add_service(self, zc, service_type, name):
            if name.casefold() == instance.casefold():
                found.set()

        def update_service(self, zc, service_type, name):
            self.add_service(zc, service_type, name)

        def remove_service(self, zc, service_type, name):
            pass

    with Zeroconf(interfaces=[ip], ip_version=IPVersion.V4Only) as client:
        browser = ServiceBrowser(client, kind, Listener())
        try:
            assert found.wait(15), "Independent multicast client did not discover the service PTR"
            info = client.get_service_info(kind, instance, timeout=5000)
            assert info and info.server.rstrip(".").lower() == endpoint.hostname, "Incorrect SRV target"
            assert info.port == endpoint.port and ip in info.parsed_addresses(IPVersion.V4Only), "Incorrect SRV port or A record"
            assert info.properties == {b"path": b"/"}, "Unexpected advertised metadata"
        finally:
            browser.cancel()
    print("Verified .local QR payloads and fresh multicast PTR, SRV, TXT and A records.")


if __name__ == "__main__":
    try:
        verify(Path(sys.argv[1]), sys.argv[2])
    except AssertionError as error:
        print(f"::error::Windows discovery check failed: {error}", flush=True)
        raise
