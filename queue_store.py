"""Durable, single-worker direct SABnzbd queue.

The SQLite database is private because it contains complete NZBLNK values.
"""
import hashlib
from service_logs import LOGS
import json
import os
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TERMINAL = {"submitted", "failed", "needs_review"}
DELIVERY_RETRY_SECONDS = 2 * 60 * 60


def canonical_link(link):
    """Normalize URL spelling while retaining every link parameter."""
    parsed = urlsplit(link.strip())
    query = urlencode(sorted(parse_qsl(parsed.query, keep_blank_values=True)), doseq=True)
    return urlunsplit((parsed.scheme.lower(), parsed.netloc, parsed.path, query, ""))


def link_hash(link):
    return hashlib.sha256(canonical_link(link).encode("utf-8")).hexdigest()


class DurableQueue:
    def __init__(self, db_path, search, sab_factory, *, search_first=False,
                 batch_max_jobs=20, batch_seconds=60, autostart=True):
        self.path = Path(db_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.search = search
        self.sab_factory = sab_factory
        self.search_first = bool(search_first)
        self.batch_max_jobs = max(1, min(int(batch_max_jobs), 20))
        self.batch_seconds = max(1, min(int(batch_seconds), 60))
        self.lock = threading.RLock()
        self.delivery_lock = threading.Lock()
        self.wake = threading.Event()
        self.stopped = False
        self.restart_pending = False
        self._initialize()
        self._recover()
        self.delivery_worker = None
        self.worker = None
        if autostart:
            self.start()

    def start(self):
        if self.worker is None:
            self.worker = threading.Thread(target=self._run, name="sab-queue", daemon=True)
            self.worker.start()
            self.delivery_worker = threading.Thread(target=self._delivery_run, name="sab-delivery", daemon=True)
            self.delivery_worker.start()

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
        return db

    @contextmanager
    def _db(self):
        db = self._connect()
        try:
            yield db
        finally:
            db.close()

    def _initialize(self):
        with self._db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS batches (
                  id TEXT PRIMARY KEY, closes_at REAL NOT NULL, closed INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS jobs (
                  id TEXT PRIMARY KEY, link TEXT NOT NULL, link_hash TEXT NOT NULL UNIQUE,
                  state TEXT NOT NULL, batch_id TEXT NOT NULL, created_at REAL NOT NULL,
                  updated_at REAL NOT NULL, file_path TEXT, nzo_ids TEXT, last_error TEXT,
                  FOREIGN KEY(batch_id) REFERENCES batches(id)
                );
                CREATE TABLE IF NOT EXISTS attempts (
                  id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL, kind TEXT NOT NULL,
                  created_at REAL NOT NULL, outcome TEXT NOT NULL, detail TEXT
                );
                CREATE TABLE IF NOT EXISTS search_runs (
                  id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL,
                  recorded_at REAL NOT NULL, parameters TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS queue_ready ON jobs(state, created_at);
            """)
            columns = {r[1] for r in db.execute("PRAGMA table_info(jobs)")}
            for name, spec in (("next_retry_at", "REAL"), ("delivery_attempts", "INTEGER NOT NULL DEFAULT 0"), ("search_started_at", "REAL"), ("search_finished_at", "REAL")):
                if name not in columns:
                    db.execute("ALTER TABLE jobs ADD COLUMN " + name + " " + spec)
        os.chmod(self.path, 0o600)

    def _recover(self):
        with self._db() as db:
            now = time.time()
            db.execute("UPDATE jobs SET state='queued', search_started_at=NULL, search_finished_at=NULL, updated_at=? WHERE state='searching'", (now,))
            db.execute("UPDATE jobs SET state='delivery_pending',updated_at=? WHERE state='delivery_check'", (now,))
            db.execute("UPDATE jobs SET state='needs_review', updated_at=?, last_error=? WHERE state='submitting'",
                       (now, "SABnzbd-Annahme nach Neustart unklar; keine erneute Übertragung."))
            db.execute("UPDATE batches SET closed=1 WHERE closes_at<=?", (now,))

    def close(self):
        self.stopped = True
        self.wake.set()
        if self.worker:
            self.worker.join(timeout=2)
        if self.delivery_worker:
            self.delivery_worker.join(timeout=2)

    def admit(self, link):
        digest = link_hash(link)
        now = time.time()
        with self.lock, self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT id,state FROM jobs WHERE link_hash=?", (digest,)).fetchone()
            if row:
                db.commit()
                return {"id": row["id"], "state": row["state"], "accepted": True, "duplicate": True}
            if db.execute("SELECT count(*) FROM jobs WHERE state IN ('queued','searching','submitting','delivery_check','delivery_pending','needs_review')").fetchone()[0]>=200:
                raise ValueError('Warteschlange voll (200 Aufträge).')
            db.execute("UPDATE batches SET closed=1 WHERE closed=0 AND closes_at<=?", (now,))
            if self.search_first:
                batch = db.execute("SELECT id,closes_at FROM batches WHERE closed=0 ORDER BY closes_at LIMIT 1").fetchone()
                if not batch:
                    batch_id = secrets.token_urlsafe(12)
                    closes_at = now + self.batch_seconds
                    db.execute("INSERT INTO batches(id,closes_at,closed) VALUES(?,?,0)", (batch_id, closes_at))
                else:
                    batch_id, closes_at = batch["id"], batch["closes_at"]
                count = db.execute("SELECT count(*) FROM jobs WHERE batch_id=?", (batch_id,)).fetchone()[0] + 1
                if count >= self.batch_max_jobs:
                    db.execute("UPDATE batches SET closed=1 WHERE id=?", (batch_id,))
            else:
                batch_id = secrets.token_urlsafe(12)
                db.execute("INSERT INTO batches(id,closes_at,closed) VALUES(?,?,1)", (batch_id, now))
            ident = secrets.token_urlsafe(18)
            db.execute("INSERT INTO jobs(id,link,link_hash,state,batch_id,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                       (ident, link, digest, "queued", batch_id, now, now))
            db.commit()
        LOGS.emit('queue',f'Auftrag {ident} dauerhaft angenommen')
        self.wake.set()
        return {"id": ident, "state": "queued", "accepted": True, "duplicate": False}

    def action(self, ident, action):
        if action not in ('delete','retry','send'):raise ValueError('Unbekannte Aktion.')
        with self.lock, self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            job=db.execute('SELECT * FROM jobs WHERE id=?',(ident,)).fetchone()
            if not job:raise ValueError('Auftrag nicht gefunden.')
            if job['state'] in ('searching','submitting','delivery_check'):raise ValueError('Auftrag läuft: erst Abschluss abwarten.')
            if action=='send':
                if job['state']!='delivery_pending':raise ValueError('Nur ausstehende NZBs können nachgesendet werden.')
                db.execute('UPDATE jobs SET next_retry_at=0 WHERE id=?',(ident,))
            elif action=='retry':
                if job['state']!='failed':raise ValueError('Nur fehlgeschlagene Suchen können erneut gestartet werden. Unklare oder bereits übergebene Aufträge zuerst in SABnzbd prüfen.')
                db.execute("UPDATE jobs SET state='queued',last_error=NULL,file_path=NULL,search_started_at=NULL,search_finished_at=NULL,updated_at=? WHERE id=?",(time.time(),ident))
                db.execute('UPDATE batches SET closed=1 WHERE id=?',(job['batch_id'],))
            else:
                if job['state']=='submitted' and self.search_first:
                    ids=json.loads(job['nzo_ids'] or '[]')
                    for nzo in ids:
                        if not db.execute("SELECT 1 FROM attempts WHERE job_id=? AND kind='resume' AND outcome='confirmed' AND detail=?",(ident,nzo)).fetchone():raise ValueError('SABnzbd-Freigabe noch offen; Eintrag noch nicht löschen.')
                db.execute('DELETE FROM search_runs WHERE job_id=?',(ident,))
                db.execute('DELETE FROM attempts WHERE job_id=?',(ident,))
                db.execute('DELETE FROM jobs WHERE id=?',(ident,))
            db.commit()
        LOGS.emit('queue',f'Auftrag {ident}: {action}')
        self.wake.set()
        return {'id':ident,'action':action,'accepted':True}

    @staticmethod
    def _timing(row):
        start, end = row['search_started_at'], row['search_finished_at']
        return {'search_started_at': start, 'search_finished_at': end,
                'search_duration_seconds': max(0, int((end if end is not None else time.time())-start)) if start is not None else None}

    def record_parameters(self, ident, parameters):
        with self._db() as db:
            db.execute('INSERT INTO search_runs(job_id,recorded_at,parameters) VALUES(?,?,?)',
                       (ident,time.time(),json.dumps(parameters,ensure_ascii=False)))

    def parameter_history(self, ident):
        with self._db() as db:
            return [{'recorded_at':r['recorded_at'], **json.loads(r['parameters'])} for r in db.execute(
                'SELECT recorded_at,parameters FROM search_runs WHERE job_id=? ORDER BY id',(ident,))]

    def summary(self):
        with self._db() as db:
            counts={r[0]:r[1] for r in db.execute('SELECT state,count(*) FROM jobs GROUP BY state')}
            rows=list(db.execute('SELECT id,state,link,next_retry_at,delivery_attempts,last_error,search_started_at,search_finished_at FROM jobs ORDER BY created_at DESC LIMIT 200'))
        jobs=[]
        for row in rows:
            from urllib.parse import parse_qs
            q=parse_qs(urlsplit(row['link']).query)
            title=(q.get('t') or q.get('h') or ['Unbenannter Auftrag'])[0][:300]
            jobs.append({'id':row['id'],'state':row['state'],'title':title, 'next_retry_at':row['next_retry_at'], 'delivery_attempts':row['delivery_attempts'], 'last_error':row['last_error'], **self._timing(row), 'search_parameters':self.parameter_history(row['id'])})
        return {'counts':counts,'jobs':jobs,'active':[j for j in jobs if j['state'] in ('searching','submitting','delivery_check')]}

    def has_active(self, include_waiting=False):
        states = ('queued','searching','submitting','delivery_check','delivery_pending') if include_waiting else ('searching','submitting','delivery_check')
        with self._db() as db:
            return bool(db.execute('SELECT 1 FROM jobs WHERE state IN ('+','.join('?' for _ in states)+') LIMIT 1', states).fetchone())

    def get(self, ident):
        with self._db() as db:
            row = db.execute("SELECT id,state,batch_id,created_at,updated_at,search_started_at,search_finished_at FROM jobs WHERE id=?", (ident,)).fetchone()
        return {**dict(row), **self._timing(row)} if row else None

    def list(self, ident=None):
        if ident:
            item = self.get(ident)
            return [item] if item else []
        with self._db() as db:
            return [{**dict(row), **self._timing(row)} for row in db.execute("SELECT id,state,batch_id,created_at,updated_at,search_started_at,search_finished_at FROM jobs ORDER BY created_at DESC LIMIT 100")]

    def release_attempts(self, ident):
        with self._db() as db:
            return db.execute("SELECT count(*) FROM attempts WHERE job_id=? AND kind='resume' AND outcome='started'", (ident,)).fetchone()[0]

    def force_state_for_test(self, ident, state):
        with self._db() as db:
            db.execute("UPDATE jobs SET state=?,updated_at=? WHERE id=?", (state, time.time(), ident))

    def _next(self):
        now = time.time()
        with self._db() as db:
            db.execute("UPDATE batches SET closed=1 WHERE closed=0 AND closes_at<=?", (now,))
            row = db.execute("""SELECT j.* FROM jobs j JOIN batches b ON b.id=j.batch_id
                              WHERE j.state='queued' AND b.closed=1 ORDER BY j.created_at LIMIT 1""").fetchone()
            if row:
                db.execute("UPDATE jobs SET state='searching',updated_at=?,search_started_at=?,search_finished_at=NULL WHERE id=?", (now, now, row["id"]))
                return dict(row)
        return None

    def _run(self):
        while not self.stopped:
            with self.lock:
                job = None if self.stopped else self._next()
            if not job:
                with self._db() as db:
                    batches=[r[0] for r in db.execute("SELECT DISTINCT batch_id FROM jobs WHERE state='submitted'")]
                for batch in batches:self._release_if_terminal(batch)
                self.wake.wait(2); self.wake.clear(); continue
            self._process(job)

    def _set(self, ident, state, *, error=None, file_path=None, nzo_ids=None):
        LOGS.emit('queue',f'Auftrag {ident}: {state}')
        fields = ["state=?", "updated_at=?"]; values = [state, time.time()]
        for key, value in (("last_error", error), ("file_path", file_path), ("nzo_ids", json.dumps(nzo_ids) if nzo_ids is not None else None)):
            if value is not None:
                fields.append(key + "=?"); values.append(value)
        values.append(ident)
        with self._db() as db:
            db.execute("UPDATE jobs SET " + ",".join(fields) + " WHERE id=?", values)

    def _attempt(self, ident, kind, outcome, detail=None):
        LOGS.emit('sab',f'Auftrag {ident}: {kind} {outcome}')
        with self._db() as db:
            db.execute("INSERT INTO attempts(job_id,kind,created_at,outcome,detail) VALUES(?,?,?,?,?)",
                       (ident, kind, time.time(), outcome, detail))

    def _process(self, job):
        LOGS.emit('queue',f'Auftrag {job["id"]}: Suche startet')
        try:
            try:
                status, result = self.search(job['link'], job['id'])
            finally:
                with self._db() as db:
                    db.execute('UPDATE jobs SET search_finished_at=? WHERE id=?',(time.time(),job['id']))
            if status != 201 or not isinstance(result, dict) or not result.get('file'):
                self._set(job['id'], 'failed', error='Suche fehlgeschlagen.')
            else:
                # Retain an immutable queue-owned artifact, independent of upstream filenames.
                import shutil
                source = Path(result['file'])
                artifact_dir = self.path.parent / 'delivery'
                artifact_dir.mkdir(mode=0o700, exist_ok=True)
                destination = artifact_dir / ('queue-'+job['id']+'.nzb')
                temporary = destination.with_suffix('.partial')
                with open(source, 'rb') as incoming, open(temporary, 'wb') as output:
                    os.fchmod(output.fileno(), 0o600)
                    shutil.copyfileobj(incoming, output)
                    output.flush()
                    os.fsync(output.fileno())
                os.replace(temporary, destination)
                directory = os.open(str(destination.parent), os.O_RDONLY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
                self._set(job['id'], 'delivery_pending', file_path=str(destination))
                self._deliver(job['id'])
        except Exception:
            self._set(job['id'], 'failed', error='Suche oder Speicherung der NZB fehlgeschlagen.')
        finally:
            self._release_if_terminal(job['batch_id'])

    def _delivery_run(self):
        # Independent from long-running searches: due deliveries are never starved.
        while not self.stopped:
            try:
                with self._db() as db:
                    ids = [r[0] for r in db.execute("SELECT id FROM jobs WHERE state='delivery_pending' AND COALESCE(next_retry_at,0)<=? ORDER BY created_at", (time.time(),))]
                for ident in ids:
                    if self.stopped:
                        break
                    self._deliver(ident)
            except Exception:
                LOGS.emit('sab', 'Nachsende-Prüfung fehlgeschlagen; erneute interne Prüfung folgt')
            time.sleep(2)

    def _defer_delivery(self, ident):
        with self._db() as db:
            db.execute("UPDATE jobs SET state='delivery_pending',next_retry_at=?,updated_at=?,last_error=? WHERE id=?",
                       (time.time()+DELIVERY_RETRY_SECONDS, time.time(), 'SABnzbd nicht erreichbar oder NZB nicht angenommen; nächste Prüfung in zwei Stunden.', ident))
        self._attempt(ident, 'delivery', 'deferred')

    def _deliver(self, ident):
        with self.delivery_lock:
            self._deliver_serial(ident)

    def _deliver_serial(self, ident):
        from sab import DeliveryNotAccepted
        from urllib.parse import parse_qs
        with self.lock, self._db() as db:
            if self.stopped or self.restart_pending:
                return
            db.execute('BEGIN IMMEDIATE')
            job = db.execute("SELECT * FROM jobs WHERE id=? AND state='delivery_pending' AND COALESCE(next_retry_at,0)<=?", (ident, time.time())).fetchone()
            if not job:
                return
            db.execute("UPDATE jobs SET state='delivery_check',delivery_attempts=delivery_attempts+1,updated_at=? WHERE id=?", (time.time(),ident))
            db.commit()
        uploading = False
        try:
            if not job['file_path'] or not Path(job['file_path']).is_file():
                self._set(ident, 'needs_review', error='Gespeicherte NZB fehlt; keine automatische neue Suche.')
                return
            # No upload has started if client construction or the read-only probe fails.
            sab = self.sab_factory()
            sab.available()
            metadata = parse_qs(urlsplit(job['link']).query, keep_blank_values=True)
            title = (metadata.get('t') or metadata.get('h') or ['nzb-monkey-'+ident])[0]
            password = (metadata.get('p') or [''])[0]
            self._set(ident, 'submitting')
            self._attempt(ident, 'upload', 'started')
            uploading = True
            ids = sab.upload(job['file_path'], title, getattr(sab,'category',''), self.search_first, password=password)
            if not ids:
                raise RuntimeError('Missing confirmation')
            self._set(ident, 'submitted', nzo_ids=ids)
            with self._db() as db:
                db.execute('UPDATE jobs SET next_retry_at=NULL,last_error=NULL WHERE id=?',(ident,))
            self._attempt(ident, 'upload', 'confirmed')
        except DeliveryNotAccepted:
            self._defer_delivery(ident)
        except Exception:
            if uploading:
                self._attempt(ident, 'upload', 'ambiguous')
                self._set(ident, 'needs_review', error='SABnzbd-Annahme unklar; gespeicherte NZB bleibt erhalten, keine automatische Wiederholung.')
            else:
                self._defer_delivery(ident)
        finally:
            self._release_if_terminal(job['batch_id'])

    def _release_if_terminal(self, batch_id):
        with self.lock:
            self._release_locked(batch_id)

    def _release_locked(self, batch_id):
        if not self.search_first:
            return
        with self._db() as db:
            states = [row[0] for row in db.execute("SELECT state FROM jobs WHERE batch_id=?", (batch_id,))]
            if not states or any(state not in TERMINAL for state in states):
                return
            rows = list(db.execute("SELECT id,nzo_ids FROM jobs WHERE batch_id=? AND state='submitted'", (batch_id,)))
        for row in rows:
            nzo_ids = json.loads(row["nzo_ids"] or "[]")
            for nzo_id in nzo_ids:
                with self._db() as db:
                    if db.execute("SELECT 1 FROM attempts WHERE job_id=? AND kind='resume' AND outcome='confirmed' AND detail=?",(row['id'],nzo_id)).fetchone():continue
                    if db.execute("SELECT count(*) FROM attempts WHERE job_id=? AND kind='resume' AND outcome='started' AND detail=?",(row['id'],nzo_id)).fetchone()[0]>=3:continue
                self._attempt(row["id"], "resume", "started", nzo_id)
                try:
                    self.sab_factory().resume(nzo_id)
                    self._attempt(row["id"], "resume", "confirmed", nzo_id)
                except Exception:
                    # Resume is idempotent; retry on a future terminal check/restart is safe.
                    self._attempt(row["id"], "resume", "failed", nzo_id)
