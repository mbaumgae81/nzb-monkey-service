import time,unittest
from progress import Progress
class ProgressTests(unittest.TestCase):
 def test_success_resets_and_errors_do_not(self):
  p=Progress();p.reset();p.update({'phase':'headers','blocks':0,'articles':0,'errors':0,'requests':1});self.assertEqual(p.snapshot()['health'],'working')
  p.update({'phase':'headers','blocks':0,'articles':0,'errors':1,'requests':2});p.last_success-=.1
  self.assertGreaterEqual(p.snapshot()['no_progress_seconds'],0)
  p.update({'phase':'headers','blocks':1,'articles':10,'errors':1,'requests':3});self.assertLess(p.snapshot()['no_progress_seconds'],2)
 def test_header_lines_read_counts_as_progress(self):
  p=Progress();p.reset();p.update({'phase':'boundaries','blocks':1,'articles':20,'errors':0,'requests':1});p.last_success-=3600
  p.update({'phase':'headers','blocks':1,'articles':20,'errors':0,'requests':1,'lines_read':25,'bytes_read':1000})
  self.assertLess(p.snapshot()['no_progress_seconds'],2);self.assertEqual(p.snapshot()['articles'],25)
 def test_rejects_invalid_samples(self):
  p=Progress();p.reset();p.update({'phase':'bogus','blocks':1,'articles':1,'errors':0,'requests':1});self.assertEqual(p.snapshot()['health'],'no_telemetry')
  p.update({'phase':'headers','blocks':-1,'articles':1,'errors':0,'requests':1});self.assertEqual(p.snapshot()['health'],'no_telemetry')
