import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import app
from search_fallback import previous_day_link


class FallbackTests(unittest.TestCase):
    link='nzblnk://?h=Header&g=alt.binaries.test&d=01.01.2026&t=Name%20X&p=a%2Bb%26c'

    def test_calendar_boundary_and_preservation(self):
        self.assertEqual(previous_day_link(self.link),self.link.replace('01.01.2026','31.12.2025'))
        self.assertIn('d=29.02.2024',previous_day_link(self.link.replace('01.01.2026','01.03.2024')))
        stamp='nzblnk://?h=x&d=1768000000&p=a%2Bz'
        self.assertEqual(previous_day_link(stamp),'nzblnk://?h=x&d=1767913600&p=a%2Bz')
        with self.assertRaises(ValueError):previous_day_link(self.link+'&d=02.01.2026')

    def run_search(self,codes,produce=False):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)
            store=SimpleNamespace(data_dir=path,output_dir=path,config_path=path/'conf',write_monkey_config=lambda:None)
            handler=object.__new__(app.Handler)
            handler.store=store;handler.monkey_binary='fake';handler.search_lock=threading.Lock()
            calls=[]
            def run(args,**kwargs):
                calls.append(args[-1])
                code=codes[len(calls)-1]
                if isinstance(code,Exception):raise code
                if code==0 and produce:(path/'result.nzb').write_text('<nzb/>')
                return SimpleNamespace(returncode=code)
            with patch.object(app.DIAGNOSTICS,'run',side_effect=run):
                status,result=handler.execute_search({'nzblnk':self.link})
            self.assertFalse(handler.search_lock.locked())
            return status,result,calls

    def test_empty_then_success_uses_previous_day_once(self):
        status,result,calls=self.run_search([4,0],produce=True)
        self.assertEqual(status,201)
        self.assertEqual(calls,[self.link,previous_day_link(self.link)])

    def test_two_empty_attempts_stop(self):
        status,result,calls=self.run_search([4,4])
        self.assertEqual(status,422);self.assertEqual(len(calls),2)
        self.assertIn('Vortag',result['error'])

    def test_errors_and_missing_output_do_not_trigger_fallback(self):
        for code in (1,2,0):
            with self.subTest(code=code):
                status,_,calls=self.run_search([code])
                self.assertEqual(status,422);self.assertEqual(calls,[self.link])
        status,_,calls=self.run_search([subprocess.TimeoutExpired('fake',10)])
        self.assertEqual(status,504);self.assertEqual(calls,[self.link])

    def test_initial_success_does_not_repeat(self):
        status,_,calls=self.run_search([0],produce=True)
        self.assertEqual(status,201);self.assertEqual(calls,[self.link])


if __name__=='__main__':unittest.main()
