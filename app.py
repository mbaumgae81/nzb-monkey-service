#!/usr/bin/env python3
import argparse,hmac,json,os,re,secrets,subprocess,tempfile,threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from diagnostics import Diagnostics
from jobs import Jobs
from queue_store import DurableQueue
from sab import SabClient
DIAGNOSTICS=Diagnostics()
JOBS=Jobs()
QUEUE=None
from pathlib import Path
from urllib.parse import urlparse,parse_qs
MAX_BODY=16384; SEARCH_TIMEOUT=12*60*60
HOST_RE=re.compile(r'^[A-Za-z0-9][A-Za-z0-9.-]{0,251}[A-Za-z0-9]$|^[A-Za-z0-9]$'); GROUP_RE=re.compile(r'^[A-Za-z0-9][A-Za-z0-9._+-]{0,199}$'); DATE_RE=re.compile(r'^(\d{2}\.\d{2}\.\d{4}|\d{10})$')
def private(path,data):
 path.parent.mkdir(parents=True,exist_ok=True); fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.new-',text=True)
 try:
  os.fchmod(fd,0o600)
  with os.fdopen(fd,'w',encoding='utf-8') as f:f.write(data)
  os.replace(tmp,path);os.chmod(path,0o600)
 except Exception: os.unlink(tmp);raise
def validate_nzblnk(link):
 if not isinstance(link,str) or len(link)>8192:raise ValueError('Ungültiger NZBLNK.')
 p=urlparse(link)
 if p.scheme.lower()!='nzblnk':raise ValueError('Die Adresse muss mit nzblnk:// beginnen.')
 q=parse_qs(p.query,keep_blank_values=True);v={k:q.get(k,[''])[0].strip() for k in ('h','g','d')}
 if not v['h'] or len(v['h'])>1024:raise ValueError('Der Parameter h fehlt oder ist zu lang.')
 gs=v['g'].split()
 if not gs or len(gs)>20 or any(not GROUP_RE.fullmatch(g) for g in gs):raise ValueError('Der Parameter g fehlt oder enthält ungültige Gruppen.')
 if not DATE_RE.fullmatch(v['d']):raise ValueError('Der Parameter d muss TT.MM.JJJJ oder ein Unix-Zeitstempel sein.')
 return v
class ConfigStore:
 def __init__(self,data):self.data_dir=data;self.settings_path=data/'settings.json';self.output_dir=data/'output';self.config_path=data/'nzb-monkey-go.conf'
 def raw(self):
  try:return json.loads(self.settings_path.read_text())
  except FileNotFoundError:return {}
 def public(self):
  x=self.raw();return {'configured':bool(x.get('host') and x.get('username') and x.get('password')),'host':x.get('host',''),'port':x.get('port',563),'ssl':x.get('ssl',True),'username':x.get('username',''),'connections':x.get('connections',2),'password_configured':bool(x.get('password')),'sab_configured':bool(x.get('sab_url') and x.get('sab_apikey')),'sab_url':x.get('sab_url',''),'sab_category':x.get('sab_category',''),'search_first':bool(x.get('search_first',False)),'indexer_first':x.get('indexer_first',False),'free_indexers':x.get('free_indexers',['nzbindex','nzbking','binsearch'])}
 def save(self,x):
  if not isinstance(x,dict):raise ValueError('Ungültige Einstellungen.')
  old=self.raw();merged=dict(old)
  for key in ('host','port','ssl','username','connections','sab_url','sab_category','search_first','indexer_first','free_indexers'):
   if key in x:merged[key]=x[key]
  for key in ('password','sab_apikey'):
   if key in x and x[key] not in ('',None):merged[key]=x[key]
  from indexer_first import validate_settings
  validate_settings(merged)
  host=str(merged.get('host','')).strip();user=str(merged.get('username','')).strip();pwd=merged.get('password','')
  if host or user or pwd:
   if not HOST_RE.fullmatch(host):raise ValueError('Ungültiger NNTP-Host.')
   if not user or len(user)>512:raise ValueError('NNTP-Benutzer fehlt oder ist zu lang.')
   if not isinstance(pwd,str) or not pwd or len(pwd)>4096 or any(ord(ch) in (10,13) for ch in pwd):raise ValueError('NNTP-Passwort fehlt oder ist ungültig.')
  try:port=int(merged.get('port',563));conn=int(merged.get('connections',2))
  except (ValueError,TypeError):raise ValueError('Port und Verbindungen müssen Zahlen sein.')
  if not 1<=port<=65535 or not 1<=conn<=10:raise ValueError('Port muss 1–65535 und Verbindungen 1–10 sein.')
  sab_url=str(merged.get('sab_url','')).strip().rstrip('/');sab_key=merged.get('sab_apikey','');category=str(merged.get('sab_category','')).strip()
  if sab_url or sab_key:
   p=urlparse(sab_url)
   if p.scheme not in ('http','https') or not p.netloc or p.username or p.password:raise ValueError('Ungültige SABnzbd-URL.')
   if not isinstance(sab_key,str) or not sab_key or len(sab_key)>512 or any(ord(ch) in (10,13) for ch in sab_key):raise ValueError('SABnzbd-API-Key fehlt oder ist ungültig.')
   if len(category)>200 or any(ord(ch) in (10,13) for ch in category):raise ValueError('Ungültige SABnzbd-Kategorie.')
  merged.update(host=host,port=port,username=user,password=pwd,sab_url=sab_url,sab_apikey=sab_key,sab_category=category,ssl=bool(merged.get('ssl',True)),connections=conn,search_first=bool(merged.get('search_first',False)))
  private(self.settings_path,json.dumps(merged,separators=(',',':')));return self.public()
 def sab_config(self):
  x=self.raw()
  if not x.get('sab_url') or not x.get('sab_apikey'):raise ValueError('SABnzbd-URL und API-Key müssen vor der Warteschlange eingerichtet werden.')
  return x['sab_url'],x['sab_apikey'],x.get('sab_category',''),bool(x.get('search_first',False))
 def monkey_config(self):
  x=self.raw()
  if not all(x.get(k) for k in ('host','username','password')):raise ValueError('NNTP-Zugangsdaten sind noch nicht vollständig eingerichtet.')
  self.output_dir.mkdir(parents=True,exist_ok=True);os.chmod(self.output_dir,0o700)
  def q(v):return str(v).replace('\\','\\\\').replace('"','\\"')
  return f'''[GENERAL]
target = "EXECUTE"
categorize = "off"
success_wait_time = 0
error_wait_time = 0
debug = false
[EXECUTE]
passtofile = false
passtoclipboard = false
nzbsavepath = "{q(self.output_dir)}"
category_folder = false
dontexecute = true
save_as_zip = false
clean_up_enable = false
[SEARCHENGINES]
nzbindex = 0
nzbking = 0
binsearch = 0
easynews = 0
directsearch = 1
[DIRECTSEARCH]
host = "{q(x['host'])}"
port = {x['port']}
ssl = {str(x['ssl']).lower()}
username = "{q(x['username'])}"
password = "{q(x['password'])}"
connections = {x['connections']}
hours = 12
forward_hours = 12
step = 20000
overview_timeout = 10
overview_retries = 2
skip = false
first_group_only = false
use_ansi_codes = false
show_counter = false
one_instance_only = true
[NZBCheck]
skip_failed = true
max_missing_segments_percent = 1
max_missing_files = 1
best_nzb = true
'''
 def write_monkey_config(self):private(self.config_path,self.monkey_config())
class Handler(BaseHTTPRequestHandler):
 token='';store=None;monkey_binary='nzb-monkey-go';search_lock=threading.Lock()
 def log_message(self,format,*args):
  # Only failures; never log query strings, bodies or Authorization headers.
  if len(args)>1 and str(args[1]).isdigit() and int(args[1])>=400:LOGS.emit('http',f'{self.command} {urlparse(self.path).path}: HTTP {args[1]}')
 def send_json(self,status,value):
  b=json.dumps(value,ensure_ascii=False).encode();self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Content-Length',str(len(b)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(b)
 def authorized(self):
  a=self.headers.get('Authorization','');return a.startswith('Bearer ') and hmac.compare_digest(a[7:],self.token)
 def read_json(self):
  try:n=int(self.headers.get('Content-Length','0'))
  except ValueError:raise ValueError('Ungültige Anfrage.')
  if n<1 or n>MAX_BODY:raise ValueError('Anfrage ist zu groß oder leer.')
  try:return json.loads(self.rfile.read(n))
  except json.JSONDecodeError:raise ValueError('Ungültiges JSON.')
 def do_GET(self):
  p=urlparse(self.path).path
  if p=='/healthz':return self.send_json(200,{'status':'ok'})
  if p=='/':return self.ui()
  if not self.authorized():return self.send_json(401,{'error':'Nicht autorisiert.'})
  if p=='/api/jobs':
   ident=parse_qs(urlparse(self.path).query).get('id',[''])[0];job=JOBS.get(ident)
   return self.send_json(200,job) if job else self.send_json(404,{'error':'Suchauftrag nicht gefunden; möglicherweise Container neu gestartet.'})
  if p=='/api/status':return self.send_json(200,DIAGNOSTICS.snapshot())
  if p=='/api/settings':return self.send_json(200,self.store.public())
  if p=='/api/logs':return self.send_json(200,{'lines':LOGS.tail(),'retention':'4 Dateien mit jeweils maximal 2 MiB; aktuelle 300 Zeilen'})
  if p=='/api/summary':
   summary=QUEUE.summary() if QUEUE else {'counts':{},'jobs':[],'active':[]}
   summary['restart_allowed']=not self.search_lock.locked() and not (QUEUE and QUEUE.has_active())
   return self.send_json(200,summary)
  if p=='/api/queue':
   ident=parse_qs(urlparse(self.path).query).get('id',[''])[0]
   return self.send_json(200,QUEUE.list(ident))
  if p=='/api/download':
   name=parse_qs(urlparse(self.path).query).get('file',[''])[0]
   if Path(name).name!=name or not name.endswith('.nzb'):return self.send_json(400,{'error':'Ungültiger Dateiname.'})
   f=self.store.output_dir/name
   if not f.is_file() or f.is_symlink():return self.send_json(404,{'error':'Nicht gefunden.'})
   b=f.read_bytes();self.send_response(200);self.send_header('Content-Type','application/x-nzb');self.send_header('Content-Length',str(len(b)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(b);return
  self.send_json(404,{'error':'Nicht gefunden.'})
 def do_POST(self):
  if not self.authorized():return self.send_json(401,{'error':'Nicht autorisiert.'})
  if QUEUE and QUEUE.restart_pending:return self.send_json(503,{'error':'Neustart läuft; bitte erneut versuchen.'})
  try:
   p=urlparse(self.path).path;x=self.read_json()
   if p=='/api/queue/action':
    if QUEUE is None:raise ValueError('Warteschlange nicht verfügbar.')
    if not isinstance(x,dict):raise ValueError('Ungültige Anfrage.')
    return self.send_json(200,QUEUE.action(str(x.get('id','')),x.get('action')))
   if p=='/api/restart':
    if not self.search_lock.acquire(False):return self.send_json(409,{'error':'Eine Suche läuft. Neustart erst nach Abschluss möglich.'})
    try:
     if QUEUE:
      with QUEUE.lock:
       if QUEUE.has_active():return self.send_json(409,{'error':'Ein Auftrag läuft. Neustart erst nach Abschluss möglich.'})
       QUEUE.stopped=True;QUEUE.restart_pending=True
     self.send_json(202,{'accepted':True})
     threading.Timer(1.0,lambda:os._exit(0)).start()
    finally:self.search_lock.release()
    return
   if p=='/api/settings':
    if QUEUE is not None and isinstance(x,dict) and 'search_first' in x:
     active=QUEUE.has_active(include_waiting=True)
     if active and bool(x['search_first'])!=QUEUE.search_first:return self.send_json(409,{'error':'Suchpriorität erst bei leerer Warteschlange ändern.'})
    result=self.store.save(x)
    if QUEUE is not None:QUEUE.search_first=result['search_first']
    return self.send_json(200,result)
   if p=='/api/queue':
    if not isinstance(x,dict):raise ValueError('Ungültige Anfrage.')
    validate_nzblnk(x.get('nzblnk'));self.store.sab_config()
    return self.send_json(202,QUEUE.admit(x['nzblnk']))
   if p=='/api/jobs':
    if not isinstance(x,dict):raise ValueError('Ungültige Anfrage.')
    validate_nzblnk(x.get('nzblnk'))
    if self.store is None:raise ValueError('Konfiguration fehlt.')
    self.store.monkey_config()
    def work():return self.execute_search(x)
    try:job=JOBS.start(work)
    except ValueError as e:return self.send_json(429,{'error':str(e)})
    return self.send_json(202,job)
   if p=='/api/search':return self.search(x)
   self.send_json(404,{'error':'Nicht gefunden.'})
  except ValueError as e:self.send_json(400,{'error':str(e)})
 def search(self,x):
  status,result=self.execute_search(x)
  return self.send_json(status,result)
 def execute_search(self,x,record_parameters=None):
  if self.store is None:raise ValueError('Konfiguration fehlt.')
  link=x.get('nzblnk') if isinstance(x,dict) else None;validate_nzblnk(link)
  if not self.search_lock.acquire(False):return 429,{'error':'Es läuft bereits eine Suche.'}
  try:
   from search_fallback import previous_day_link
   self.store.write_monkey_config()
   from indexer_first import search_indexers
   if hasattr(self.store,'raw'):
    result=search_indexers(self.store,self.monkey_binary,link,DIAGNOSTICS.run,record_parameters,LOGS.emit)
    if result is not None:return result
   for attempt in range(2):
    if record_parameters:
     from parameter_snapshot import snapshot
     record_parameters(snapshot(link,self.store.config_path.read_text(),SEARCH_TIMEOUT,attempt+1))
    before={p:p.stat().st_mtime_ns for p in self.store.output_dir.glob('*.nzb')}
    with tempfile.TemporaryDirectory(prefix='search-',dir=self.store.data_dir) as wd:r=DIAGNOSTICS.run([self.monkey_binary,'--config',str(self.store.config_path),link],cwd=wd,timeout=SEARCH_TIMEOUT)
    out=[p for p in self.store.output_dir.glob('*.nzb') if p not in before or p.stat().st_mtime_ns!=before[p]]
    if r.returncode==0 and len(out)==1:return 201,{'file':out[0].name}
    if attempt==0 and r.returncode==4 and not out:
     link=previous_day_link(link)
     LOGS.emit('search','Keine Treffer: einmaliger zweiter Suchlauf mit Datum einen Tag früher')
     continue
    return 422,{'error':'Auch am Vortag keine NZB gefunden.' if attempt and r.returncode==4 else 'Keine NZB gefunden oder die Suche ist fehlgeschlagen.'}
  except subprocess.TimeoutExpired:return 504,{'error':'Die Suche hat das Zeitlimit überschritten.'}
  finally:self.search_lock.release()
 def ui(self):
  b=(UI+DIAGNOSTIC_UI+AUTH_UI+QUEUE_UI+INDEXER_UI+DASHBOARD_UI+LOGS_UI).encode();self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Content-Length',str(len(b)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(b)
UI='''<!doctype html><html lang=de><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>NZB Monkey</title><style>:root{--page:#f3f6fa;--surface:#fff;--surface-muted:#f7f9fc;--text:#172033;--muted:#536176;--border:#d6deea;--primary:#075985;--primary-hover:#06466b;--secondary:#e8eef5;--danger:#b4233c;--danger-hover:#8f1d32;--focus:#0e7490}*{box-sizing:border-box}body{font:16px/1.5 system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;color:var(--text);max-width:1280px;margin:2rem auto;padding:0 1rem 3rem;background:var(--page)}h1{font-size:clamp(1.55rem,4vw,2rem);margin:0 0 .25rem}h2{font-size:1.25rem;margin-top:0}h3{font-size:1rem;margin:1.5rem 0 .5rem}section{background:var(--surface);padding:1.25rem;margin:1rem 0;border:1px solid var(--border);border-radius:10px;box-shadow:0 1px 2px rgb(15 23 42 / .04)}label{display:block;margin:.85rem 0;color:var(--text);font-weight:600}input,textarea,button{box-sizing:border-box;font:inherit}input,textarea{width:100%;margin-top:.35rem;padding:.65rem .7rem;color:var(--text);background:#fff;border:1px solid #aebacc;border-radius:6px}input:focus,textarea:focus,button:focus-visible{outline:3px solid color-mix(in srgb,var(--focus) 35%,transparent);outline-offset:2px;border-color:var(--focus)}input:disabled,textarea:disabled,button:disabled{cursor:not-allowed;opacity:.55}textarea{height:8rem;resize:vertical}button{min-height:2.75rem;width:100%;padding:.6rem .9rem;background:var(--primary);color:#fff;border:1px solid transparent;border-radius:6px;font-weight:650;cursor:pointer;transition:background-color .15s ease,box-shadow .15s ease}button:hover:not(:disabled){background:var(--primary-hover);box-shadow:0 1px 2px rgb(15 23 42 / .18)}.g{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:1rem}.err{color:#9f1239}.ok{color:#166534}pre{overflow:auto;padding:.75rem;background:var(--surface-muted);border:1px solid var(--border);border-radius:6px;color:var(--text)}#status,#authInfo{margin:.75rem 0}@media(max-width:600px){body{margin:1rem auto;padding:0 .75rem 2rem}section{padding:1rem}.g{grid-template-columns:1fr}}</style><h1>NZB Monkey Direkt-Suche</h1><section><label>API-Token<input id=token type=password autocomplete=off></label><button onclick=load()>Verbinden</button></section><section><h2>NNTP-Einstellungen</h2><div class=g><label>Host<input id=host></label><label>Port<input id=port type=number></label></div><label><input id=ssl type=checkbox checked style="width:auto"> TLS/SSL</label><div class=g><label>Benutzer<input id=username></label><label>Verbindungen (1–10)<input id=connections type=number></label></div><label>Passwort<input id=password type=password autocomplete=new-password placeholder="leer lassen, um es beizubehalten"></label><button onclick=save()>Speichern</button></section><section><h2>NZBLNK suchen</h2><p>Benötigt h, g und d. Suchreihenfolge gemäß Konfiguration; Direktsuche benötigt h, g und d.</p><textarea id=nzblnk placeholder="nzblnk://?h=...&g=alt.binaries...&d=01.01.2024"></textarea><button onclick=search()>NZB lokal erzeugen</button></section><p id=status class=err></p><script>const S=x=>{document.getElementById('status').textContent=x;document.getElementById('status').className=x.startsWith('OK')?'ok':'err'},A=async(p,m='GET',b)=>{let r=await fetch(p,{method:m,headers:{Authorization:'Bearer '+token.value,'Content-Type':'application/json'},body:b?JSON.stringify(b):null}),d=await r.json();if(!r.ok)throw Error(d.error);return d};async function load(){try{let d=await A('/api/settings');for(let k of['host','port','username','connections'])window[k].value=d[k]||'';ssl.checked=d.ssl;S('OK: verbunden; Passwort '+(d.password_configured?'gespeichert':'nicht gesetzt'))}catch(e){S(e.message)}}async function save(){try{let d=await A('/api/settings','POST',{host:host.value,port:port.value,ssl:ssl.checked,username:username.value,password:password.value,connections:connections.value});password.value='';S('OK: gespeichert')}catch(e){S(e.message)}}async function search(){S('Suche läuft auf dem Usenet-Server. Das kann mehrere Minuten dauern; bitte nicht erneut starten.');try{let d=await A('/api/search','POST',{nzblnk:nzblnk.value});S('OK: NZB gespeichert: '+d.file);let r=await fetch('/api/download?file='+encodeURIComponent(d.file),{headers:{Authorization:'Bearer '+token.value}});if(!r.ok)throw Error('Download fehlgeschlagen');let u=URL.createObjectURL(await r.blob()),a=document.createElement('a');a.href=u;a.download=d.file;a.click();setTimeout(()=>URL.revokeObjectURL(u),30000)}catch(e){S(e.message)}}</script>'''
QUEUE_UI='''<section><h2>SABnzbd-Warteschlange</h2><label>SABnzbd-URL<input id=sab_url placeholder="http://sabnzbd:8080"></label><label>API-Key<input id=sab_apikey type=password placeholder="leer lassen, um ihn beizubehalten"></label><label>Kategorie<input id=sab_category></label><label><input id=search_first type=checkbox style="width:auto"> Erst suchen, dann eigene SAB-Jobs gemeinsam freigeben</label><button onclick=queueSubmit()>An SABnzbd-Warteschlange senden</button><pre id=queue_status></pre></section><script>const oldSave=save,oldLoad=load;save=async()=>{try{await A('/api/settings','POST',{host:host.value,port:port.value,ssl:ssl.checked,username:username.value,password:password.value,connections:connections.value,sab_url:sab_url.value,sab_apikey:sab_apikey.value,sab_category:sab_category.value,search_first:search_first.checked});password.value='';sab_apikey.value='';S('OK: Einstellungen gespeichert')}catch(e){S(e.message)}};load=async()=>{await oldLoad();try{let d=await A('/api/settings');sab_url.value=d.sab_url||'';sab_category.value=d.sab_category||'';search_first.checked=!!d.search_first;sab_apikey.value=''}catch(e){}};async function queueSubmit(){try{let d=await A('/api/queue','POST',{nzblnk:nzblnk.value});queue_status.textContent='Auftrag '+d.id+' · '+d.state+(d.duplicate?' · bereits vorhanden':'');let q=await A('/api/queue?id='+encodeURIComponent(d.id));queue_status.textContent=q.map(x=>x.id+' · '+x.state).join('\\n')}catch(e){queue_status.textContent=e.message}}</script>'''
DIAGNOSTIC_UI='''<section><h2>Suchdiagnose</h2><p id=diagstate>Bitte zuerst verbinden.</p><pre id=progressDetail style="white-space:pre-wrap"></pre><pre id=diaglog style="white-space:pre-wrap"></pre><p>Geschützte, gefilterte Prozessmeldungen; keine Prozentanzeige. Zeitlimit: 12 Stunden. Stillstandswarnung nach 5 Minuten ohne erfolgreiche Abfrage.</p></section><script>let dpbusy=false;async function pollDiagnostics(){if(dpbusy||!token.value)return;dpbusy=true;try{let d=await A('/api/status');const names={idle:'Noch keine Suche seit dem Containerstart',running:'Suche läuft',finished:'Monkey beendet',failed:'Monkey fehlgeschlagen',timeout:'Zeitlimit erreicht'};document.getElementById('diagstate').textContent=(names[d.state]||d.state)+' · '+d.elapsed_seconds+' Sekunden · '+d.output_events+' Ausgabeereignisse'+(d.exit_code===null?'':' · Exit-Code '+d.exit_code);let pr=d.progress||{};let pl={connecting:'Verbinde',boundaries:'Zeitbereich ermitteln',headers:'Artikelübersichten durchsuchen',result:'Ergebnis verarbeiten'};document.getElementById('progressDetail').textContent=d.state==='running'&&pr.health?('Fortschritt: '+(pl[pr.phase]||pr.phase||'Suche läuft')+' · Blöcke: '+(pr.blocks||0)+' · Artikel: '+(pr.articles||0)+' · Anfragen: '+(pr.requests||0)+' · Fehler: '+(pr.errors||0)+' · '+(pr.articles_per_second||0)+' Artikel/s · ohne Fortschritt: '+(pr.no_progress_seconds||0)+'s · '+(pr.health==='possibly_stalled'?'Möglicherweise festgefahren':pr.health==='waiting'?'Warte auf Serverantwort':'Arbeitet')):'';document.getElementById('diaglog').textContent=d.diagnostics.map(x=>x.seconds+'s: '+x.message).join('\\n');}catch(e){document.getElementById('diagstate').textContent=e.message;}finally{dpbusy=false}}setInterval(pollDiagnostics,2000);</script>'''
AUTH_UI='''<script>
const authKey='nzb-monkey-token';let connected=false;
const authInfo=document.createElement('p');authInfo.id='authInfo';token.parentElement.parentElement.append(authInfo);
const forget=document.createElement('button');forget.className='action-secondary';forget.textContent='Abmelden / gespeicherten Token entfernen';token.parentElement.parentElement.append(forget);
function lockForms(v){for(const id of ['host','port','ssl','username','connections','password'])document.getElementById(id).disabled=v;for(const b of document.querySelectorAll('button'))if(['Speichern','NZB lokal erzeugen'].includes(b.textContent))b.disabled=v;}
load=async function(){token.value=token.value.trim();lockForms(true);connected=false;authInfo.textContent='Verbindung wird geprüft …';if(!token.value){authInfo.textContent='Nicht verbunden: API-Token einmal eingeben.';return;}try{const d=await A('/api/settings');for(const k of ['host','port','username','connections'])document.getElementById(k).value=d[k]??'';document.getElementById('ssl').checked=d.ssl;document.getElementById('password').value='';connected=true;lockForms(false);try{localStorage.setItem(authKey,token.value);authInfo.textContent='Verbunden · Token auf diesem Browser gespeichert · NNTP-Einstellungen geladen';}catch(e){authInfo.textContent='Verbunden · Browser blockiert das Speichern des Tokens';}S('OK: Einstellungen geladen; Passwort '+(d.password_configured?'gespeichert':'noch nicht gesetzt'));}catch(e){authInfo.textContent='Nicht verbunden: Token prüfen. Gespeicherte NNTP-Daten bleiben unverändert.';S(e.message);}};
forget.onclick=()=>{try{localStorage.removeItem(authKey)}catch(e){}token.value='';connected=false;lockForms(true);for(const k of ['host','port','username','connections','password'])document.getElementById(k).value='';authInfo.textContent='Abgemeldet. Server-Einstellungen bleiben gespeichert.';};
token.addEventListener('input',()=>{connected=false;lockForms(true);authInfo.textContent='Token geändert – bitte Verbinden anklicken.'});
lockForms(true);try{token.value=localStorage.getItem(authKey)||''}catch(e){}load();
</script>'''
from indexer_ui import UI as INDEXER_UI
from queue_ui import UI as QUEUE_UI
from logs_ui import UI as LOGS_UI
from service_logs import LOGS
from dashboard_ui import UI as DASHBOARD_UI

def main():
 a=argparse.ArgumentParser();a.add_argument('--data-dir',default=os.getenv('DATA_DIR','/data'));a.add_argument('--monkey-binary',default=os.getenv('MONKEY_BINARY','/usr/local/bin/nzb-monkey-go'));a.add_argument('--port',type=int,default=int(os.getenv('PORT','8080')));x=a.parse_args();s=ConfigStore(Path(x.data_dir));s.data_dir.mkdir(parents=True,exist_ok=True);os.chmod(s.data_dir,0o700);tp=s.data_dir/'api-token';t=os.getenv('API_TOKEN') or (tp.read_text().strip() if tp.exists() else secrets.token_urlsafe(32));
 if not tp.exists() and not os.getenv('API_TOKEN'):private(tp,t+'\n')
 LOGS.configure(s.data_dir);LOGS.emit('service','Dienst gestartet; persistente Logs aktiv')
 Handler.store,Handler.token,Handler.monkey_binary=s,t,x.monkey_binary
 global QUEUE
 def queue_search(link,job_id):
  runner=object.__new__(Handler)
  queue=QUEUE
  if queue is None:raise RuntimeError('Warteschlange noch nicht initialisiert.')
  status,result=runner.execute_search({'nzblnk':link},record_parameters=lambda parameters:queue.record_parameters(job_id,parameters))
  if status==201:result={'file':str(s.output_dir/result['file'])}
  return status,result
 def sab_factory():
  url,key,category,_=s.sab_config();return SabClient(url,key,category)
 QUEUE=DurableQueue(s.data_dir/'queue.sqlite3',queue_search,sab_factory,search_first=s.public().get('search_first',False),autostart=False)
 QUEUE.start()
 ThreadingHTTPServer(('0.0.0.0',x.port),Handler).serve_forever()
if __name__=='__main__':main()
