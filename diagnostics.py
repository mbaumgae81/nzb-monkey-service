import collections, os, re, subprocess, threading, time
import json
from progress import Progress
from service_logs import LOGS
from urllib.parse import urlsplit,parse_qs

class Diagnostics:
 def __init__(self):
  self.progress=Progress()
  self.lock=threading.Lock();self.started=None;self.state='idle';self.lines=collections.deque(maxlen=80);self.code=None;self.total=0
 def begin(self):
  with self.lock:self.progress.reset();self.started=time.monotonic();self.state='running';self.lines.clear();self.code=None;self.total=0
 def snapshot(self):
  with self.lock:return {'state':self.state,'elapsed_seconds':int(time.monotonic()-self.started) if self.started and self.state=='running' else getattr(self,'elapsed',0),'exit_code':self.code,'output_events':self.total,'diagnostics':list(self.lines),'progress':self.progress.snapshot()}
 def consume(self,pipe,secret_values=()):
  # Do not publish arbitrary upstream text: it includes credentials, URLs and subjects.
  patterns=[('connect','Verbindungsaufbau'),('auth','Authentifizierung'),('boundar','Zeitbereich wird ermittelt'),('overview','Artikelübersichten werden abgefragt'),('searching in','Newsgroup wird durchsucht'),('articles','Artikel werden verarbeitet'),('messages','Artikel werden verarbeitet'),('retry','Abfrage wird wiederholt'),('timeout','Zeitüberschreitung bei einer Serverabfrage'),('error','Monkey meldet einen Fehler'),('warn','Monkey meldet eine Warnung'),('found','Suchtreffer werden verarbeitet'),('saving','NZB wird gespeichert')]
  import codecs
  decoder=codecs.getincrementaldecoder('utf-8')(errors='replace');pending=''
  try:
   while True:
    chunk=os.read(pipe.fileno(),4096)
    if not chunk:break
    decoded=decoder.decode(chunk).replace('\r','\n');pending+=decoded
    parts=pending.split('\n');pending=parts.pop();classification=[]
    for line in parts:
     if line.startswith('MONKEY_PROGRESS '):
      try:
       sample=json.loads(line[len('MONKEY_PROGRESS '):])
       if isinstance(sample,dict):
        with self.lock:self.progress.update(sample)
      except (ValueError,TypeError):pass
     elif line.strip():LOGS.emit('monkey',line,secret_values);classification.append(line)
    if len(pending)>8192:LOGS.emit('monkey','[überlange Ausgabezeile ausgelassen]');pending=''
    text='\n'.join(classification).lower()
    if text.strip():
     with self.lock:
      self.total+=1
      for needle,message in patterns:
       if needle in text:
        if not self.lines or self.lines[-1]['message']!=message:self.lines.append({'seconds':int(time.monotonic()-self.started),'message':message})
  finally:
   if pending.strip():LOGS.emit('monkey',pending,secret_values)
   pipe.close()
 def run(self,args,**kwargs):
  self.begin()
  secret_values=[]
  for arg in args:
   if str(arg).lower().startswith('nzblnk:'):secret_values.extend(parse_qs(urlsplit(arg).query).get('p',[]))
  LOGS.emit('service','Monkey-Suchprozess gestartet')
  try:
   with subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,cwd=kwargs.get('cwd')) as p:
    reader=threading.Thread(target=self.consume,args=(p.stdout,secret_values),daemon=True);reader.start()
    try:p.wait(timeout=kwargs['timeout'])
    except subprocess.TimeoutExpired:
     p.kill();p.wait();reader.join(timeout=3)
     with self.lock:self.state='timeout'
     raise
    reader.join(timeout=3)
    with self.lock:self.state='finished' if p.returncode==0 else 'failed';self.code=p.returncode
    return subprocess.CompletedProcess(args,p.returncode)
  except subprocess.TimeoutExpired:raise
  except Exception:
   with self.lock:self.state='failed'
   raise
  finally:
   with self.lock:self.elapsed=int(time.monotonic()-self.started)
   LOGS.emit('service',f'Monkey beendet: Zustand={self.state}, Exit-Code={self.code}, Dauer={self.elapsed}s')
