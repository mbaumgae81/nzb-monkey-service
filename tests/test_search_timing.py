import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from queue_store import DurableQueue
from test_queue import FakeSab

class SearchTimingTests(unittest.TestCase):
    def job(self,q,ident):
        row=q.get(ident)
        assert row is not None
        return row

    link='nzblnk://?h=Release&g=alt.binaries.test&d=01.01.2024'

    def test_running_finished_failure_and_retry(self):
        with tempfile.TemporaryDirectory() as root:
            q=DurableQueue(Path(root)/'queue.db',lambda *_:(422,{}),lambda:FakeSab(),autostart=False,batch_max_jobs=1)
            ident=q.admit(self.link)['id']
            self.assertIsNone(self.job(q,ident)['search_started_at'])
            with patch('queue_store.time.time',return_value=100):job=q._next()
            with patch('queue_store.time.time',return_value=145):
                self.assertEqual(self.job(q,ident)['search_duration_seconds'],45)
                self.assertIsNone(self.job(q,ident)['search_finished_at'])
                q._process(job)
            with patch('queue_store.time.time',return_value=900):
                self.assertEqual(self.job(q,ident)['search_duration_seconds'],45)
                self.assertEqual(q.summary()['jobs'][0]['search_finished_at'],145)
                self.assertEqual(q.list()[0]['search_started_at'],100)
            q.close()
            q=DurableQueue(Path(root)/'queue.db',lambda *_:(422,{}),lambda:FakeSab(),autostart=False,batch_max_jobs=1)
            self.assertEqual(self.job(q,ident)['search_duration_seconds'],45)
            q.action(ident,'retry')
            self.assertIsNone(self.job(q,ident)['search_started_at'])
            q.close()

    def test_sab_wait_not_included_and_exception_records_end(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'result.nzb';path.write_text('<nzb/>')
            sab=FakeSab()
            sab.available=lambda:(_ for _ in ()).throw(ConnectionRefusedError())
            q=DurableQueue(Path(root)/'queue.db',lambda *_:(201,{'file':str(path)}),lambda:sab,autostart=False,batch_max_jobs=1)
            ident=q.admit(self.link)['id']
            with patch('queue_store.time.time',return_value=100):job=q._next()
            with patch('queue_store.time.time',return_value=160):q._process(job)
            with patch('queue_store.time.time',return_value=10000):
                self.assertEqual(self.job(q,ident)['search_duration_seconds'],60)
                self.assertEqual(self.job(q,ident)['state'],'delivery_pending')
            other=q.admit(self.link+'&other=1')['id']
            with patch('queue_store.time.time',return_value=200):job=q._next()
            q.search=lambda *_:(_ for _ in ()).throw(RuntimeError())
            with patch('queue_store.time.time',return_value=225):q._process(job)
            self.assertEqual(self.job(q,other)['search_duration_seconds'],25)
            q.close()

    def test_interrupted_search_resets_timing_on_recovery(self):
        with tempfile.TemporaryDirectory() as root:
            factory=lambda:DurableQueue(Path(root)/'queue.db',lambda *_:(422,{}),lambda:FakeSab(),autostart=False,batch_max_jobs=1)
            q=factory();ident=q.admit(self.link)['id'];q._next();q.close()
            q=factory()
            self.assertEqual(self.job(q,ident)['state'],'queued')
            self.assertIsNone(self.job(q,ident)['search_duration_seconds'])
            q.close()
