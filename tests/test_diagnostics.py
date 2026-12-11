import sys,subprocess,threading,time,unittest
from diagnostics import Diagnostics
class DiagnosticTests(unittest.TestCase):
 def test_filters_secrets_and_captures_output(self):
  d=Diagnostics();d.run([sys.executable,'-c','print("password: secret-example; overview request")'],timeout=3)
  s=d.snapshot();self.assertEqual(s['state'],'finished');self.assertGreater(s['output_events'],0);self.assertNotIn('secret-example',str(s));self.assertIn('Artikelübersichten',str(s))
 def test_telemetry_does_not_create_article_or_error_diagnostics(self):
  d=Diagnostics();code="import json;print('MONKEY_PROGRESS '+json.dumps({'phase':'headers','blocks':0,'articles':5,'errors':2,'requests':3,'lines_read':10}));print('overview done')"
  d.run([sys.executable,'-c',code],timeout=3);s=d.snapshot();msgs=[x['message'] for x in s['diagnostics']]
  self.assertNotIn('Monkey meldet einen Fehler',msgs);self.assertEqual(s['progress']['articles'],10);self.assertEqual(s['progress']['lines_read'],10)
 def test_timeout_and_cleanup(self):
  d=Diagnostics()
  with self.assertRaises(subprocess.TimeoutExpired):d.run([sys.executable,'-c','import time;time.sleep(10)'],timeout=.1)
  self.assertEqual(d.snapshot()['state'],'timeout')
 def test_failure_code(self):
  d=Diagnostics();d.run([sys.executable,'-c','raise SystemExit(7)'],timeout=3);self.assertEqual(d.snapshot()['exit_code'],7)
 def test_running_visible_concurrently(self):
  d=Diagnostics();t=threading.Thread(target=lambda:d.run([sys.executable,'-c','import time;print("overview",flush=True);time.sleep(.4)'],timeout=3));t.start();time.sleep(.15);self.assertEqual(d.snapshot()['state'],'running');t.join()
