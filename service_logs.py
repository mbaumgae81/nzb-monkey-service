"""Bounded, redacted application logs; never expose arbitrary filesystem paths."""
import json,logging,logging.handlers,re,threading
from pathlib import Path
from urllib.parse import quote,quote_plus
class ServiceLogs:
 def __init__(self):self.root=None;self.logger=None;self.lock=threading.RLock()
 def configure(self,root):
  self.root=Path(root);d=self.root/'logs';d.mkdir(mode=0o700,exist_ok=True);d.chmod(0o700)
  self.logger=logging.getLogger('monkey-private');self.logger.setLevel(logging.INFO);self.logger.propagate=False
  for h in self.logger.handlers[:]:h.close();self.logger.removeHandler(h)
  h=logging.handlers.RotatingFileHandler(d/'service.log',maxBytes=2*1024*1024,backupCount=3,encoding='utf-8');h.setFormatter(logging.Formatter('%(asctime)s %(message)s'));self.logger.addHandler(h)
  (d/'service.log').chmod(0o600)
 def clean(self,text,secrets=()):
  text=re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]','',str(text));values=list(secrets)
  if self.root:
   try:
    x=json.loads((self.root/'settings.json').read_text());values.extend(x.get(k,'') for k in ('password','sab_apikey','username'))
   except (OSError,ValueError):pass
   try:values.append((self.root/'api-token').read_text().strip())
   except OSError:pass
  for v in sorted(set(str(v) for v in values if v),key=len,reverse=True):
   for form in {v,quote(v,safe=''),quote_plus(v)}:text=text.replace(form,'[REDACTED]')
  text=re.sub(r'nzblnk:[^\s]+','[NZBLNK entfernt]',text,flags=re.I)
  text=re.sub(r'(?i)((?:password|passwort|api[_-]?key|token|authorization)\s*[:=]\s*).*',r'\1[REDACTED]',text)
  return ''.join(c for c in text if c=='\t' or ord(c)>=32)[:4096]
 def emit(self,source,text,secrets=()):
  if self.logger:
   with self.lock:self.logger.info('[%s] %s',source,self.clean(text,secrets))
 def tail(self,limit=300):
  if not self.root:return []
  from collections import deque
  result=deque(maxlen=max(1,min(int(limit),1000)))
  with self.lock:
   for i in [3,2,1,0]:
    p=self.root/'logs'/('service.log'+('.'+str(i) if i else ''))
    try:
     with p.open() as f:
      for line in f:result.append(self.clean(line.rstrip()))
    except FileNotFoundError:pass
  return list(result)
LOGS=ServiceLogs()
