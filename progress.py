import time
class Progress:
 def __init__(self):self.reset()
 def reset(self):
  self.sample=None;self.last_success=time.monotonic();self.last_sample=None;self.rate=0
 def update(self,x):
  if x.get('phase') not in ('connecting','boundaries','headers','result'):return
  if any(not isinstance(x.get(k),int) or isinstance(x[k],bool) or x[k]<0 for k in ('blocks','articles','errors','requests')):return
  for k in ('lines_read','bytes_read'):
   if k in x and (not isinstance(x[k],int) or isinstance(x[k],bool) or x[k]<0):return
  x=dict(x)
  if x.get('phase') in ('headers','result') and isinstance(x.get('lines_read'),int):x['articles']=max(x['articles'],x['lines_read'])
  now=time.monotonic();old=self.sample
  if old is None or x['blocks']>old['blocks'] or x['articles']>old['articles']:
   self.last_success=now
  if old and self.last_sample and now>self.last_sample:self.rate=max(0,(x['articles']-old['articles'])/(now-self.last_sample))
  self.sample=dict(x);self.last_sample=now
 def snapshot(self):
  now=time.monotonic();idle=int(now-self.last_success);sample_age=int(now-self.last_sample) if self.last_sample else None
  health='working' if idle<15 else 'waiting'
  if idle>=300:health='possibly_stalled'
  return {**(self.sample or {}),'health':health if self.sample else 'no_telemetry','no_progress_seconds':idle,'sample_age_seconds':sample_age,'articles_per_second':round(self.rate,1),'warning_after_seconds':300}
