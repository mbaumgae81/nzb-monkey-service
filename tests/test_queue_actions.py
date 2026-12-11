import tempfile,unittest
from pathlib import Path
from queue_store import DurableQueue
class QueueActions(unittest.TestCase):
 def test_retry_delete_and_guards(self):
  with tempfile.TemporaryDirectory() as t:
   q=DurableQueue(Path(t)/'q.db',lambda *_:None,lambda:None,autostart=False)
   link='nzblnk://?h=Test&g=alt.test&d=01.01.2026'
   ident=q.admit(link)['id']
   with self.assertRaises(ValueError):q.action(ident,'retry')
   q.force_state_for_test(ident,'failed');q.action(ident,'retry');self.assertEqual(q.get(ident)['state'],'queued')
   q.force_state_for_test(ident,'searching')
   with self.assertRaises(ValueError):q.action(ident,'delete')
   with self.assertRaises(ValueError):q.action(ident,'retry')
   q.force_state_for_test(ident,'needs_review')
   with self.assertRaises(ValueError):q.action(ident,'retry')
   q.action(ident,'delete');self.assertIsNone(q.get(ident));self.assertFalse(q.admit(link)['duplicate'])
