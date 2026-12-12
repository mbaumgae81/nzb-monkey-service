import configparser
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import app
from indexer_first import search_indexers,validate_settings

LINK='nzblnk://?h=Header&g=alt.binaries.test&d=10.12.2026&p=hidden'

class IndexerTests(unittest.TestCase):
    def store(self,root,enabled=True,selected=None):
        s=app.ConfigStore(Path(root))
        s.save({'host':'news.example','username':'test-user','password':'private-password','indexer_first':enabled,'free_indexers':selected if selected is not None else ['nzbindex','nzbking','binsearch']})
        s.write_monkey_config()
        return s

    def test_persistence_validation_and_legacy_default(self):
        with tempfile.TemporaryDirectory() as root:
            s=app.ConfigStore(Path(root));self.assertFalse(s.public()['indexer_first'])
            self.store(root,selected=['nzbking'])
            self.assertEqual(s.public()['free_indexers'],['nzbking'])
            self.assertTrue(s.public()['indexer_first'])
            for invalid in ({'indexer_first':'yes'},{'free_indexers':['evil']},{'free_indexers':[]},{'free_indexers':['nzbindex','nzbindex']}):
                with self.assertRaises(ValueError):s.save(invalid)
            self.assertEqual(s.public()['free_indexers'],['nzbking'])
            s.save({'connections':3});self.assertTrue(s.public()['indexer_first'])

    def test_indexer_hit_stops_before_direct_and_records_snapshot(self):
        with tempfile.TemporaryDirectory() as root:
            s=self.store(root);original=s.config_path.read_text();seen=[];records=[]
            def run(args,**kw):
                c=configparser.ConfigParser();c.read(args[2]);seen.append(c.get('SEARCHENGINES','directsearch'))
                self.assertEqual(c.get('SEARCHENGINES','nzbindex'),'1')
                self.assertEqual(kw['timeout'],60)
                self.assertEqual(Path(args[2]).stat().st_mode & 0o777,0o600)
                (s.output_dir/'hit.nzb').write_text('<nzb/>')
                return SimpleNamespace(returncode=0)
            h=object.__new__(app.Handler);h.store=s;h.monkey_binary='fake';h.search_lock=threading.Lock()
            with patch.object(app.DIAGNOSTICS,'run',side_effect=run):status,result=h.execute_search({'nzblnk':LINK},records.append)
            self.assertEqual(status,201);self.assertEqual(seen,['0'])
            self.assertEqual(records[0]['engine'],'nzbindex');self.assertEqual(records[0]['kind'],'indexer')
            self.assertIsNone(records[0]['search_window'])
            self.assertEqual(s.config_path.read_text(),original)

    def test_empty_error_timeout_continue_to_direct_then_vortag(self):
        with tempfile.TemporaryDirectory() as root:
            s=self.store(root);seen=[];dates=[];records=[]
            def run(args,**kw):
                c=configparser.ConfigParser();c.read(args[2]);active=[k for k,v in c.items('SEARCHENGINES') if v=='1'];seen.extend(active);dates.append(args[-1])
                if active==['nzbindex']:return SimpleNamespace(returncode=1)
                if active==['nzbking']:raise subprocess.TimeoutExpired('fake',60)
                if active==['binsearch']:return SimpleNamespace(returncode=2)
                if len(seen)==4:return SimpleNamespace(returncode=4)
                (s.output_dir/'direct.nzb').write_text('<nzb/>');return SimpleNamespace(returncode=0)
            h=object.__new__(app.Handler);h.store=s;h.monkey_binary='fake';h.search_lock=threading.Lock()
            with patch.object(app.DIAGNOSTICS,'run',side_effect=run):status,result=h.execute_search({'nzblnk':LINK},records.append)
            self.assertEqual(status,201)
            self.assertEqual(seen,['nzbindex','nzbking','binsearch','directsearch','directsearch'])
            self.assertIn('09.12.2026',dates[-1]);self.assertEqual(len(records),5)

    def test_disabled_never_calls_indexer(self):
        with tempfile.TemporaryDirectory() as root:
            s=self.store(root,enabled=False)
            def run(*a,**k):self.fail('Indexer unexpectedly called')
            self.assertIsNone(search_indexers(s,'fake',LINK,run,None,lambda *a:None))

if __name__=='__main__':unittest.main()
