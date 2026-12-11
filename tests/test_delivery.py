import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from queue_store import DurableQueue, DELIVERY_RETRY_SECONDS
from sab import DeliveryNotAccepted
from test_queue import FakeSab, wait_for


class DeliveryTests(unittest.TestCase):
    link = 'nzblnk://?h=Header&t=Display&g=test&d=01.01.2024&p=private'

    def setup_queue(self, root, sab, **kwargs):
        self.searches = []
        def search(link, ident):
            self.searches.append(ident)
            path = Path(root) / (ident+'.nzb')
            path.write_text('<nzb/>')
            return 201, {'file': str(path)}
        return DurableQueue(Path(root)/'queue.db', search, lambda: sab, autostart=False, **kwargs)

    def process(self, q):
        job = q.admit(self.link)
        q._process(q._next())
        return job['id']

    def test_offline_persists_two_hour_deadline_and_restart_sends_without_search(self):
        with tempfile.TemporaryDirectory() as root:
            sab = FakeSab()
            sab.available = lambda: (_ for _ in ()).throw(ConnectionRefusedError())
            q = self.setup_queue(root, sab)
            before = time.time()
            ident = self.process(q)
            row = q.summary()['jobs'][0]
            self.assertEqual(row['state'], 'delivery_pending')
            self.assertGreaterEqual(row['next_retry_at'], before+7200)
            self.assertEqual(DELIVERY_RETRY_SECONDS,7200)
            self.assertEqual(sab.uploads, [])
            self.assertNotIn('private', str(q.summary()))
            q.close()
            q = DurableQueue(Path(root)/'queue.db', lambda *_: self.fail('search repeated'), lambda: sab, autostart=False)
            self.assertEqual(q.get(ident)['state'], 'delivery_pending')
            sab.available = lambda: True
            q._deliver(ident)  # Not due yet: no upload.
            self.assertEqual(sab.uploads, [])
            q.action(ident,'send')
            q._deliver(ident)
            self.assertEqual(q.get(ident)['state'],'submitted')
            self.assertEqual(len(sab.uploads),1)
            self.assertEqual(sab.uploads[0][1],'Display')
            q._deliver(ident)
            self.assertEqual(len(sab.uploads),1)
            q.close()

    def test_ambiguous_upload_preserved_not_retried(self):
        with tempfile.TemporaryDirectory() as root:
            sab=FakeSab()
            sab.upload=lambda *a, **k: (_ for _ in ()).throw(TimeoutError())
            q=self.setup_queue(root,sab)
            ident=self.process(q)
            self.assertEqual(q.get(ident)['state'],'needs_review')
            self.assertTrue((Path(root)/(ident+'.nzb')).exists())
            for action in ('send','retry'):
                with self.assertRaises(ValueError):q.action(ident,action)
            q._deliver(ident)
            self.assertEqual(q.summary()['jobs'][0]['delivery_attempts'],1)
            q.close()

    def test_explicit_rejection_retries_but_missing_file_does_not(self):
        with tempfile.TemporaryDirectory() as root:
            sab=FakeSab()
            sab.upload=lambda *a, **k: (_ for _ in ()).throw(DeliveryNotAccepted())
            q=self.setup_queue(root,sab)
            ident=self.process(q)
            self.assertEqual(q.get(ident)['state'],'delivery_pending')
            (Path(root)/'delivery'/('queue-'+ident+'.nzb')).unlink()
            q.action(ident,'send');q._deliver(ident)
            self.assertEqual(q.get(ident)['state'],'needs_review')
            q.close()

    def test_retry_worker_runs_while_search_worker_is_busy(self):
        with tempfile.TemporaryDirectory() as root:
            sab=FakeSab()
            q=self.setup_queue(root,sab)
            sab.available=lambda: (_ for _ in ()).throw(ConnectionRefusedError())
            ident=self.process(q)
            sab.available=lambda: True
            q.action(ident,'send')
            started=threading.Event();release=threading.Event()
            def busy(*args):
                started.set();release.wait(8);return 422,{}
            q.search=busy
            q.admit(self.link+'&other=1')
            q.worker=threading.Thread(target=q._run,daemon=True);q.worker.start()
            self.assertTrue(started.wait(2))
            q.delivery_worker=threading.Thread(target=q._delivery_run,daemon=True);q.delivery_worker.start()
            try:
                self.assertEqual(wait_for(q,ident)['state'],'submitted')
                self.assertFalse(release.is_set())
            finally:
                release.set();q.close()

    def test_artifact_filename_collision_does_not_change_pending_nzb(self):
        with tempfile.TemporaryDirectory() as root:
            sab=FakeSab();q=self.setup_queue(root,sab)
            shared=Path(root)/'upstream.nzb'
            def search(link,ident):
                shared.write_text('second' if 'second' in link else 'first')
                return 201,{'file':str(shared)}
            q.search=search
            sab.available=lambda: (_ for _ in ()).throw(ConnectionRefusedError())
            first=q.admit(self.link)['id'];q._process(q._next())
            second=q.admit(self.link+'&second=1')['id'];q._process(q._next())
            self.assertEqual((Path(root)/'delivery'/('queue-'+first+'.nzb')).read_text(),'first')
            self.assertEqual((Path(root)/'delivery'/('queue-'+second+'.nzb')).read_text(),'second')
            contents=[]
            def upload(path,*args,**kwargs):
                contents.append(Path(path).read_text());return ['owned']
            sab.upload=upload;sab.available=lambda: True
            q.action(first,'send');q._deliver(first)
            self.assertEqual(contents,['first'])
            q.close()

    def test_pending_delivery_capacity_is_bounded(self):
        with tempfile.TemporaryDirectory() as root:
            q=self.setup_queue(root,FakeSab())
            for i in range(200):
                ident=q.admit(self.link+'&unique='+str(i))['id']
                q.force_state_for_test(ident,'delivery_pending')
            with self.assertRaisesRegex(ValueError,'200'):
                q.admit(self.link+'&overflow=1')
            self.assertTrue(q.admit(self.link+'&unique=0')['duplicate'])
            q.close()

    def test_search_first_holds_batch_until_deferred_delivery_is_accepted(self):
        with tempfile.TemporaryDirectory() as root:
            sab=FakeSab();q=self.setup_queue(root,sab,search_first=True,batch_max_jobs=2)
            first=q.admit(self.link)['id']
            second=q.admit(self.link+'&second=1')['id']
            q._process(q._next())
            self.assertEqual(sab.resumes,[])
            sab.available=lambda: (_ for _ in ()).throw(ConnectionRefusedError())
            q._process(q._next())
            self.assertEqual(q.get(second)['state'],'delivery_pending')
            self.assertEqual(sab.resumes,[])
            sab.available=lambda: True
            q.action(second,'send');q._deliver(second)
            self.assertEqual(sab.resumes,['SABnzbd_nzo_1','SABnzbd_nzo_2'])
            q.close()

    def test_restart_during_readonly_check_is_retryable(self):
        with tempfile.TemporaryDirectory() as root:
            sab=FakeSab();q=self.setup_queue(root,sab)
            sab.available=lambda: (_ for _ in ()).throw(ConnectionRefusedError())
            ident=self.process(q)
            q.action(ident,'send');q.force_state_for_test(ident,'delivery_check');q.close()
            sab.available=lambda: True
            q=DurableQueue(Path(root)/'queue.db',lambda *_:self.fail('search repeated'),lambda:sab,autostart=False)
            self.assertEqual(q.get(ident)['state'],'delivery_pending')
            q._deliver(ident)
            self.assertEqual(q.get(ident)['state'],'submitted')
            q.close()

    def test_parallel_claim_uploads_once(self):
        with tempfile.TemporaryDirectory() as root:
            sab=FakeSab();q=self.setup_queue(root,sab)
            sab.available=lambda: (_ for _ in ()).throw(ConnectionRefusedError())
            ident=self.process(q)
            sab.available=lambda: True
            q.action(ident,'send')
            threads=[threading.Thread(target=q._deliver,args=(ident,)) for _ in range(5)]
            for t in threads:t.start()
            for t in threads:t.join()
            self.assertEqual(len(sab.uploads),1)
            q.close()


class HttpDeliveryTests(unittest.TestCase):
    def test_http_offline_online_and_ambiguous_response(self):
        import json
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from sab import SabClient
        state={'online':False,'posts':0,'ambiguous':False}
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):
                body=json.dumps({'version':'test'} if state['online'] else {'error':'offline'}).encode()
                self.send_response(200 if state['online'] else 503)
                self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
            def do_POST(self):
                self.rfile.read(int(self.headers['Content-Length']))
                state['posts']+=1
                if state['ambiguous']:
                    self.close_connection=True
                    return
                body=b'{"status":true,"nzo_ids":["owned-id"]}'
                self.send_response(200);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as root:
                file=Path(root)/'saved.nzb';file.write_text('<nzb/>')
                calls=[]
                def search(*args):calls.append(1);return 201,{'file':str(file)}
                q=DurableQueue(Path(root)/'queue.db',search,lambda:SabClient('http://127.0.0.1:'+str(server.server_port),'disposable'),autostart=False)
                try:
                    ident=q.admit(DeliveryTests.link)['id'];q._process(q._next())
                    self.assertEqual(q.get(ident)['state'],'delivery_pending')
                    self.assertEqual(state['posts'],0)
                    state['online']=True
                    q.action(ident,'send');q._deliver(ident)
                    self.assertEqual(q.get(ident)['state'],'submitted')
                    self.assertEqual(calls,[1]);self.assertEqual(state['posts'],1)
                    state['ambiguous']=True
                    other=q.admit(DeliveryTests.link+'&x=2')['id'];q._process(q._next())
                    self.assertEqual(q.get(other)['state'],'needs_review')
                    q._deliver(other)
                    self.assertEqual(state['posts'],2)
                finally:q.close()
        finally:server.shutdown();server.server_close()


if __name__=='__main__':unittest.main()
