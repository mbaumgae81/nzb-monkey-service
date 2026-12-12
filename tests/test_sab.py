import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from sab import SabClient


class FakeSab(BaseHTTPRequestHandler):
    calls = []
    def log_message(self, *args): pass
    def do_GET(self):
        body = b'{"version":"test"}'
        self.send_response(200); self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body)

    def do_POST(self):
        query = parse_qs(urlparse(self.path).query)
        body_in=self.rfile.read(int(self.headers.get('Content-Length',0)))
        query['_name_occurrences']=[str(len(query.get('nzbname',[]))+body_in.count(b'name="nzbname"'))]
        query['_has_password']=[str(b'name="password"\r\n\r\ntest-extraction-secret\r\n' in body_in)]
        type(self).calls.append(query)
        payload = {"status": True, "nzo_ids": ["SABnzbd_nzo_test"]} if query.get("mode") == ["addfile"] else {"status": True}
        body = json.dumps(payload).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)


class SabClientTests(unittest.TestCase):
    def test_upload_paused_and_resume_use_fake_sab_server(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), FakeSab)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            with tempfile.TemporaryDirectory() as root:
                nzb = Path(root) / "release.nzb"; nzb.write_text("<nzb/>")
                client = SabClient("http://127.0.0.1:%d" % server.server_port, "not-a-real-key", "films")
                self.assertEqual(client.upload(nzb, "nzb-monkey-marker", "films", True, password="test-extraction-secret"), ["SABnzbd_nzo_test"])
                client.resume("SABnzbd_nzo_test")
            self.assertEqual(FakeSab.calls[0]['_name_occurrences'],['1'])
            self.assertEqual(FakeSab.calls[0]['_has_password'],['True'])
            self.assertEqual(FakeSab.calls[0]["priority"], ["-2"])
            self.assertEqual(FakeSab.calls[0]["nzbname"], ["nzb-monkey-marker"])
            self.assertEqual(FakeSab.calls[1]["name"], ["resume"])
            self.assertEqual(FakeSab.calls[1]["value"], ["SABnzbd_nzo_test"])
        finally:
            server.shutdown(); server.server_close()


if __name__ == "__main__": unittest.main()
