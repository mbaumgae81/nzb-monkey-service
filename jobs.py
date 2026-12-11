"""One bounded in-memory asynchronous job; never stores links in public state."""
import secrets, threading
class Jobs:
 def __init__(self):self.lock=threading.Lock();self.job=None
 def start(self,work):
  with self.lock:
   if self.job and self.job['state']=='running':raise ValueError('Es läuft bereits eine Suche.')
   ident=secrets.token_urlsafe(24);self.job={'id':ident,'state':'running','status':None,'result':None}
  def run():
   try:status,result=work()
   except Exception:status,result=500,{'error':'Interner Suchfehler.'}
   with self.lock:
    if self.job is not None:self.job.update(state='finished',status=status,result=result)
  threading.Thread(target=run,daemon=True).start();return {'id':ident}
 def get(self,ident):
  with self.lock:
   if not self.job or not secrets.compare_digest(self.job['id'],ident):return None
   return dict(self.job)
