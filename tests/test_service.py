import os
import tempfile
import unittest
from pathlib import Path

from app import ConfigStore, Handler, validate_nzblnk


class NzbLinkTests(unittest.TestCase):
    def test_accepts_required_directsearch_parameters(self):
        data = validate_nzblnk("nzblnk://?h=Release+Name&g=alt.binaries.test&d=01.01.2024")
        self.assertEqual(data["h"], "Release Name")
        self.assertEqual(data["g"], "alt.binaries.test")

    def test_rejects_missing_date(self):
        with self.assertRaisesRegex(ValueError, "d"):
            validate_nzblnk("nzblnk://?h=Release&g=alt.binaries.test")

    def test_rejects_invalid_group(self):
        with self.assertRaisesRegex(ValueError, "g"):
            validate_nzblnk("nzblnk://?h=Release&g=bad/group&d=1704067200")


class ConfigTests(unittest.TestCase):
    def test_settings_are_mode_600_and_secret_is_not_returned(self):
        with tempfile.TemporaryDirectory() as directory:
            store = ConfigStore(Path(directory))
            settings = store.save({"host": "news.example", "port": 563, "ssl": True,
                                   "username": "alice", "password": "secret", "connections": 2})
            self.assertEqual(settings["username"], "alice")
            self.assertTrue(settings["password_configured"])
            self.assertNotIn("password", settings)
            self.assertEqual(os.stat(Path(directory) / "settings.json").st_mode & 0o777, 0o600)
            self.assertIn('directsearch = 1', store.monkey_config())
            self.assertIn('nzbindex = 0', store.monkey_config())
            self.assertIn('nzbsavepath = "' + str(Path(directory) / "output") + '"', store.monkey_config())


class ApiTests(unittest.TestCase):
    def test_auth_accepts_bearer_token_and_rejects_other(self):
        handler = object.__new__(Handler)
        handler.token = "a" * 32
        handler.headers = {"Authorization": "Bearer " + handler.token}
        self.assertTrue(handler.authorized())
        handler.headers = {"Authorization": "Bearer wrong"}
        self.assertFalse(handler.authorized())


if __name__ == "__main__":
    unittest.main()

class MockIntegrationTests(unittest.TestCase):
    """HTTP integration with a local fake monkey; no NNTP/network is used."""
    def test_settings_and_search_with_mock_monkey(self):
        import json
        import socket
        import subprocess
        import sys
        import time
        from urllib.request import Request, urlopen
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            mock = root / "mock-monkey"
            mock.write_text("#!/usr/bin/env python3\nimport re,sys,pathlib\nc=pathlib.Path(sys.argv[sys.argv.index('--config')+1]).read_text()\np=pathlib.Path(re.search(r'nzbsavepath = \\\"([^\\\"]+)',c).group(1));p.mkdir(exist_ok=True);(p/'mock.nzb').write_text('<nzb/>')\n")
            mock.chmod(0o700)
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0)); port = sock.getsockname()[1]
            env = {**os.environ, "API_TOKEN": "test-token"}
            proc = subprocess.Popen([sys.executable, str(Path(__file__).parents[1] / "app.py"), "--data-dir", str(root / "data"), "--monkey-binary", str(mock), "--port", str(port)], env=env)
            try:
                for _ in range(30):
                    try:
                        urlopen(f"http://127.0.0.1:{port}/healthz", timeout=.2); break
                    except OSError: time.sleep(.05)
                headers = {"Authorization": "Bearer test-token", "Content-Type": "application/json"}
                def post(path, data):
                    request = Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(data).encode(), headers=headers, method="POST")
                    return json.loads(urlopen(request, timeout=2).read())
                public = post("/api/settings", {"host":"news.example","port":563,"ssl":True,"username":"u","password":"p","connections":1})
                self.assertNotIn("password", public)
                result = post("/api/search", {"nzblnk":"nzblnk://?h=Mock&g=alt.binaries.test&d=01.01.2024"})
                self.assertEqual(result["file"], "mock.nzb")
                self.assertTrue((root / "data" / "output" / "mock.nzb").exists())
                job = post('/api/jobs', {'nzblnk':'nzblnk://?h=Mock&g=alt.binaries.test&d=01.01.2024'})
                for _ in range(40):
                    request = Request(f"http://127.0.0.1:{port}/api/jobs?id={job['id']}", headers=headers)
                    state=json.loads(urlopen(request,timeout=2).read())
                    if state['state']=='finished':break
                    time.sleep(.05)
                self.assertEqual(state['status'],201)
                self.assertEqual(state['result'],{'file':'mock.nzb'})
                self.assertNotIn('nzblnk',str(state))
                from test_sab import FakeSab
                import threading
                from http.server import ThreadingHTTPServer
                FakeSab.calls=[]
                sab=ThreadingHTTPServer(('127.0.0.1',0),FakeSab)
                threading.Thread(target=sab.serve_forever,daemon=True).start()
                try:
                    post('/api/settings',{'sab_url':f'http://127.0.0.1:{sab.server_port}','sab_apikey':'fake-test-key','search_first':False})
                    accepted=post('/api/queue',{'nzblnk':'nzblnk://?h=QueueMock&g=alt.binaries.test&d=01.01.2024'})
                    self.assertTrue(accepted['accepted'])
                    for _ in range(60):
                        req=Request(f"http://127.0.0.1:{port}/api/queue?id={accepted['id']}",headers=headers)
                        queued=json.loads(urlopen(req,timeout=2).read())[0]
                        if queued['state'] in ('submitted','failed','needs_review'):break
                        time.sleep(.05)
                    self.assertEqual(queued['state'],'submitted')
                    self.assertEqual(FakeSab.calls[0]['mode'],['addfile'])
                finally:sab.shutdown();sab.server_close()
            finally:
                proc.terminate(); proc.wait(timeout=3)
