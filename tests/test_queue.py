import os
import tempfile
import threading
import time
import unittest
from pathlib import Path

from queue_store import DurableQueue


class FakeSab:
    def __init__(self):
        self.uploads = []
        self.resumes = []
        self.lock = threading.Lock()

    def available(self):
        return True

    def upload(self, file_path, nzbname, category, paused, password=""):
        with self.lock:
            self.uploads.append((Path(file_path).name, nzbname, category, paused))
            return ["SABnzbd_nzo_" + str(len(self.uploads))]

    def resume(self, nzo_id):
        with self.lock:
            self.resumes.append(nzo_id)


def wait_for(queue, job_id, wanted=("submitted", "failed", "needs_review")):
    for _ in range(100):
        job = queue.get(job_id)
        if job["state"] in wanted:
            return job
        time.sleep(.02)
    raise AssertionError("job did not finish: " + repr(queue.get(job_id)))


class DurableQueueTests(unittest.TestCase):
    link = "nzblnk://?h=Release&g=alt.binaries.test&d=01.01.2024"

    def make_queue(self, root, sab, search, **kwargs):
        return DurableQueue(Path(root) / "queue.sqlite3", search, lambda: sab, **kwargs)

    def test_persisted_duplicate_is_replayed_without_second_search(self):
        with tempfile.TemporaryDirectory() as root:
            sab = FakeSab(); searches = []
            def search(link, job_id):
                searches.append(job_id)
                output = Path(root) / (job_id + ".nzb"); output.write_text("nzb")
                return 201, {"file": str(output)}
            queue = self.make_queue(root, sab, search)
            first = queue.admit(self.link)
            second = queue.admit(self.link)
            self.assertFalse(first["duplicate"])
            self.assertTrue(second["duplicate"])
            self.assertEqual(first["id"], second["id"])
            wait_for(queue, first["id"])
            self.assertEqual(len(searches), 1)
            queue.close()

    def test_restart_recovers_searching_and_marks_submitting_needs_review(self):
        with tempfile.TemporaryDirectory() as root:
            sab = FakeSab()
            queue = self.make_queue(root, sab, lambda link, job_id: (500, {}), autostart=False)
            queued = queue.admit(self.link)
            queue.force_state_for_test(queued["id"], "searching")
            other = queue.admit(self.link + "&x=1")
            queue.force_state_for_test(other["id"], "submitting")
            queue.close()
            recovered = self.make_queue(root, sab, lambda link, job_id: (500, {}), autostart=False)
            self.assertEqual(recovered.get(queued["id"])["state"], "queued")
            self.assertEqual(recovered.get(other["id"])["state"], "needs_review")
            recovered.close()

    def test_single_worker_runs_searches_sequentially_and_isolates_failure(self):
        with tempfile.TemporaryDirectory() as root:
            sab = FakeSab(); timeline = []
            def search(link, job_id):
                timeline.append(("start", job_id, len([x for x in timeline if x[0] == "start"])))
                if "Bad" in link:
                    return 422, {"error": "not found"}
                output = Path(root) / (job_id + ".nzb"); output.write_text("nzb")
                return 201, {"file": str(output)}
            queue = self.make_queue(root, sab, search)
            one = queue.admit(self.link)
            two = queue.admit(self.link.replace("Release", "Bad"))
            three = queue.admit(self.link.replace("Release", "Good"))
            self.assertEqual(wait_for(queue, one["id"])["state"], "submitted")
            self.assertEqual(wait_for(queue, two["id"])["state"], "failed")
            self.assertEqual(wait_for(queue, three["id"])["state"], "submitted")
            self.assertEqual(len(timeline), 3)
            self.assertEqual(len(sab.uploads), 2)
            queue.close()

    def test_batch_deadline_releases_only_owned_paused_jobs_after_failure(self):
        with tempfile.TemporaryDirectory() as root:
            sab = FakeSab()
            def search(link, job_id):
                if "Bad" in link:
                    return 422, {"error": "missing"}
                output = Path(root) / (job_id + ".nzb"); output.write_text("nzb")
                return 201, {"file": str(output)}
            queue = self.make_queue(root, sab, search, search_first=True, batch_max_jobs=20, batch_seconds=1)
            good = queue.admit(self.link)
            bad = queue.admit(self.link.replace("Release", "Bad"))
            wait_for(queue, good["id"])
            wait_for(queue, bad["id"])
            self.assertEqual(sab.uploads[0][3], True)
            for _ in range(100):
                if sab.resumes == ["SABnzbd_nzo_1"]:
                    break
                time.sleep(.02)
            self.assertEqual(sab.resumes, ["SABnzbd_nzo_1"])
            self.assertEqual(queue.release_attempts(good["id"]), 1)
            queue.close()

    def test_batch_max_boundary_does_not_wait_for_deadline(self):
        with tempfile.TemporaryDirectory() as root:
            sab = FakeSab()
            def search(link, job_id):
                output = Path(root) / (job_id + ".nzb"); output.write_text("nzb")
                return 201, {"file": str(output)}
            queue = self.make_queue(root, sab, search, search_first=True, batch_max_jobs=2, batch_seconds=1)
            a = queue.admit(self.link)
            b = queue.admit(self.link.replace("Release", "Other"))
            wait_for(queue, a["id"]); wait_for(queue, b["id"])
            for _ in range(100):
                if len(sab.resumes) == 2:
                    break
                time.sleep(.02)
            self.assertEqual(len(sab.resumes), 2)
            queue.close()


if __name__ == "__main__":
    unittest.main()
