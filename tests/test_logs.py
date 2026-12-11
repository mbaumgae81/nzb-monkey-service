import tempfile,unittest,json,sys
from pathlib import Path
from unittest.mock import patch
from service_logs import ServiceLogs
from diagnostics import Diagnostics
class LogsTests(unittest.TestCase):
 def test_redaction_and_persistence(self):
  with tempfile.TemporaryDirectory() as t:
   p=Path(t);(p/'settings.json').write_text(json.dumps({'password':'nntp-secret','sab_apikey':'sab-secret'}));(p/'api-token').write_text('token-secret')
   log=ServiceLogs();log.configure(p)
   log.emit('test','nntp-secret sab-secret token-secret nzblnk://?h=foo&p=link-secret',('link-secret',))
   text='\n'.join(log.tail());self.assertNotIn('secret',text);self.assertIn('REDACTED',text)
   self.assertEqual((p/'logs/service.log').stat().st_mode & 511,384)
   log.configure(p);self.assertTrue(log.tail())
 def test_subprocess_stacktrace_and_split_password(self):
  with tempfile.TemporaryDirectory() as t:
   log=ServiceLogs();log.configure(t)
   code='import os,time;os.write(1,b"split-");time.sleep(.03);os.write(1,b"secret\\n");print("panic: runtime error");print("/src/main.go:99")'
   with patch('diagnostics.LOGS',log):Diagnostics().run([sys.executable,'-c',code,'nzblnk://?p=split-secret'],timeout=3)
   text='\n'.join(log.tail());self.assertNotIn('split-secret',text);self.assertIn('panic: runtime error',text);self.assertIn('/src/main.go:99',text)
