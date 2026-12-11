import tempfile,unittest
from pathlib import Path
from queue_store import DurableQueue
class DashboardTests(unittest.TestCase):
 def test_counts_titles_and_no_password(self):
  with tempfile.TemporaryDirectory() as t:
   q=DurableQueue(Path(t)/'q.db',lambda *_:None,lambda:None,autostart=False)
   q.admit('nzblnk://?h=Header&t=Testtitel&g=alt.test&d=01.01.2026&p=private-extract-secret')
   x=q.summary();self.assertEqual(x['counts'],{'queued':1});self.assertEqual(x['jobs'][0]['title'],'Testtitel');self.assertNotIn('private-extract-secret',str(x));self.assertEqual(x['active'],[])
