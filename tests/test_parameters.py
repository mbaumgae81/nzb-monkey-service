import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import app
from parameter_snapshot import snapshot
from queue_store import DurableQueue

CONFIG='''[DIRECTSEARCH]
host = news.example
username = private-user
password = private-login
connections = 2
hours = 12
forward_hours = 12
[GENERAL]
api_key = private-key
'''
LINK='nzblnk://?h=Header&g=alt.binaries.test&d=10.12.2026&t=Title&p=private-extraction&unknown=private-extra'

class ParameterTests(unittest.TestCase):
    def test_secret_filter_and_window(self):
        data=snapshot(LINK,CONFIG,43200,1)
        encoded=json.dumps(data)
        for secret in ('private-user','private-login','private-key','private-extraction','private-extra'):
            self.assertNotIn(secret,encoded)
        self.assertTrue(data['extraction_password_present'])
        self.assertEqual(data['link_parameters']['h'],['Header'])
        self.assertEqual(data['configuration']['DIRECTSEARCH']['connections'],'2')
        self.assertIsNotNone(data['search_window'])

    def test_persistence_history_and_delete(self):
        with tempfile.TemporaryDirectory() as root:
            factory=lambda:DurableQueue(Path(root)/'queue.db',None,None,autostart=False)
            q=factory();ident=q.admit(LINK)['id']
            q.record_parameters(ident,snapshot(LINK,CONFIG,43200,1));q.close()
            q=factory()
            self.assertEqual(len(q.summary()['jobs'][0]['search_parameters']),1)
            q.record_parameters(ident,snapshot(LINK.replace('10.12.2026','09.12.2026'),CONFIG,43200,2))
            self.assertEqual(q.parameter_history(ident)[1]['kind'],'previous_day')
            q.action(ident,'delete');self.assertEqual(q.parameter_history(ident),[]);q.close()

    def test_snapshot_is_recorded_for_each_actual_attempt(self):
        import threading
        with tempfile.TemporaryDirectory() as root:
            path=Path(root);config=path/'conf';config.write_text(CONFIG)
            h=object.__new__(app.Handler)
            h.store=SimpleNamespace(config_path=config,output_dir=path,data_dir=path,write_monkey_config=lambda:None)
            h.search_lock=threading.Lock();h.monkey_binary='fake'
            recorded=[]
            with patch.object(app.DIAGNOSTICS,'run',return_value=SimpleNamespace(returncode=4)):
                code,_=h.execute_search({'nzblnk':LINK},record_parameters=recorded.append)
            self.assertEqual(code,422)
            self.assertEqual([x['link_parameters']['d'] for x in recorded],[['10.12.2026'],['09.12.2026']])
            self.assertEqual(len(recorded),2)
