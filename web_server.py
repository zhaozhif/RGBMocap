"""ExMR Web Server — zero-dependency, uses only Python stdlib."""
import argparse, json, mimetypes, os, re, shutil, socket, subprocess, sys, threading, time, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT        = Path(__file__).resolve().parent
PROJECTS    = ROOT / "projects"
UPLOADS     = ROOT / ".web_uploads"
STAGE       = ROOT / ".web_stage"
STATIC_HTML = """<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="utf-8"/>
<title>ExMR Mocap</title>
<style>
:root{--bg:#0f1117;--card:#1a1d27;--accent:#4f9cf9;--ok:#3dd68c;--err:#f05252;--muted:#6b7280;--text:#e5e7eb}
*{box-sizing:border-box;margin:0;padding:0}
body{background:var(--bg);color:var(--text);font-family:'Segoe UI',system-ui,sans-serif;min-height:100vh;display:flex;flex-direction:column;align-items:center;padding:2rem 1rem}
h1{font-size:1.5rem;font-weight:600;margin-bottom:.3rem}
.sub{color:var(--muted);margin-bottom:2rem;font-size:.85rem}
.card{background:var(--card);border-radius:12px;padding:1.5rem;width:100%;max-width:560px;margin-bottom:1.5rem;box-shadow:0 4px 24px rgba(0,0,0,.4)}
.card h2{font-size:.95rem;margin-bottom:1rem;color:var(--accent)}
.drop{border:2px dashed #374151;border-radius:10px;padding:2rem;text-align:center;cursor:pointer;transition:border-color .2s}
.drop:hover,.drop.over{border-color:var(--accent)}
.drop p{color:var(--muted);font-size:.82rem}
.btn{display:inline-flex;align-items:center;gap:.4rem;background:var(--accent);color:#fff;border:none;border-radius:8px;padding:.55rem 1.1rem;font-size:.88rem;cursor:pointer;margin-top:.8rem;opacity:1;transition:opacity .15s}
.btn:disabled{opacity:.35;cursor:not-allowed}
.bar-wrap{height:5px;background:#374151;border-radius:3px;overflow:hidden;margin-top:.7rem;display:none}
.bar-fill{height:100%;background:var(--accent);border-radius:3px;transition:width .3s}
.hint{font-size:.78rem;color:var(--muted);margin-top:.3rem}
.err-text{color:var(--err);font-size:.78rem;margin-top:.4rem}
.job-row{background:#23262f;border-radius:8px;padding:.7rem 1rem;margin-bottom:.5rem;display:flex;justify-content:space-between;align-items:center;gap:.8rem}
.job-info .jid{font-size:.85rem;font-weight:600}
.job-info .jmsg{font-size:.75rem;color:var(--muted);margin-top:.2rem}
.badge{font-size:.68rem;padding:.15rem .45rem;border-radius:4px;font-weight:700;white-space:nowrap}
.b-run{background:#1e3a5f;color:var(--accent)}
.b-ok{background:#1a3d2e;color:var(--ok)}
.b-err{background:#3d1f1f;color:var(--err)}
.jlinks{display:flex;gap:.4rem;flex-shrink:0}
.jlink{background:#2d313c;color:var(--text);border:1px solid #374151;border-radius:5px;padding:.25rem .6rem;font-size:.73rem;text-decoration:none;cursor:pointer;white-space:nowrap}
.jlink:hover{border-color:var(--accent);color:var(--accent)}
footer{margin-top:1.5rem;color:var(--muted);font-size:.73rem}
</style>
</head>
<body>
<h1>ExMR Mocap Server</h1>
<p class="sub">上传视频 → 运行追踪 → 下载 FBX / BVH</p>

<div class="card">
  <h2>&#128230; 上传视频</h2>
  <div class="drop" id="drop">
    <p>拖放视频到这里，或点击选择<br/><span style="font-size:.72rem">MP4 / MOV / AVI / MKV，最大 4 GB</span></p>
  </div>
  <input type="file" id="fi" accept=".mp4,.mov,.avi,.mkv,.webm,.wmv" style="display:none"/>
  <div class="bar-wrap" id="ub"><div class="bar-fill" id="uf" style="width:0%"></div></div>
  <p class="hint" id="ust"></p>
  <button class="btn" id="runBtn" disabled>&#9654; Run Pipeline</button>
</div>

<div class="card">
  <h2>&#128202; Jobs</h2>
  <div id="jlist"><p style="color:var(--muted);font-size:.82rem">暂无任务</p></div>
</div>

<footer>ExMR Web Server · <span id="dot" style="color:var(--ok)">● Online</span></footer>

<script>
const $=s=>document.querySelector(s);
let selected=null;
const drop=$('#drop'), fi=$('#fi');
drop.onclick=()=>fi.click();
drop.ondragover=e=>{e.preventDefault();drop.classList.add('over')};
drop.ondragleave=()=>drop.classList.remove('over');
drop.ondrop=e=>{e.preventDefault();drop.classList.remove('over');if(e.dataTransfer.files[0])handle(e.dataTransfer.files[0])};
fi.onchange=()=>{if(fi.files[0])handle(fi.files[0])};

async function handle(file){
  selected=file;
  $('#ust').textContent='已选: '+file.name+' ('+(file.size/1048576).toFixed(1)+' MB)';
  const bar=$('#ub'),fill=$('#uf'); bar.style.display='block'; fill.style.width='10%';
  try{
    const fd=new FormData();fd.append('file',file);
    const r=await fetch('/upload',{method:'POST',body:fd});
    if(!r.ok)throw new Error(await r.text());
    const d=await r.json();
    fill.style.width='100%';
    $('#ust').textContent+='  ✓ 上传完成';
    $('#runBtn').disabled=false;
    $('#runBtn').onclick=()=>startJob(d.id);
  }catch(e){
    fill.style.background='var(--err)';
    $('#ust').textContent='上传失败: '+e.message;selected=null;
  }
}

async function startJob(videoId){
  try{
    const r=await fetch('/run/'+encodeURIComponent(videoId),{method:'POST'});
    if(!r.ok)throw new Error(await r.text());
    const d=await r.json();pollJob(d.job_id);
  }catch(e){alert('启动失败: '+e.message)}
}

async function pollJob(id){
  const tick=async()=>{
    try{
      const r=await fetch('/status/'+id);if(!r.ok)return;
      const j=await r.json();render(j);
      if(!j.finished)setTimeout(tick,2500);
    }catch(e){setTimeout(tick,3500)}
  };tick();
}

function render(j){
  const list=$('#jlist');
  let el=document.getElementById('j-'+j.job_id);
  if(!el){
    el=document.createElement('div');el.className='job-row';el.id='j-'+j.job_id;
    el.innerHTML=`<div class="job-info"><div class="jid">${j.job_id}</div><div class="jmsg" id="m-${j.job_id}"></div><div class="bar-wrap" id="b-${j.job_id}" style="display:block;height:4px"><div class="bar-fill" id="f-${j.job_id}" style="width:0%;background:var(--accent)"></div></div><div class="err-text" id="e-${j.job_id}"></div></div><div class="jlinks" id="l-${j.job_id}"></div>`;
    const ph=list.querySelector('p');if(ph)ph.remove();
    list.prepend(el);
  }
  const cls=j.status==='done'?'b-ok':j.status==='failed'?'b-err':'b-run';
  const txt=j.status==='done'?'Done':j.status==='failed'?'Failed':'Running';
  let badge=el.querySelector('.badge');
  if(!badge){badge=document.createElement('span');badge.className='badge '+cls;el.querySelector('.jid').after(badge)}
  else{badge.className='badge '+cls}
  badge.textContent=txt;
  $('#m-'+j.job_id).textContent=j.message||'';
  $('#f-'+j.job_id).style.width=(j.total?((j.progress/j.total)*100):0)+'%';
  $('#e-'+j.job_id).textContent=j.error||'';
  if(j.finished&&j.output){
    $('#l-'+j.job_id).innerHTML=`
      <a class="jlink" href="/dl/fbx/${j.job_id}" download>⬇ FBX</a>
      <a class="jlink" href="/dl/bvh/${j.job_id}" download>⬇ BVH</a>`;
  }
}

(async()=>{
  try{const r=await fetch('/jobs');(await r.json()).forEach(render)}catch(e){}
})();
</script>
</body>
</html>
"""


def ensure_dirs():
    for d in (PROJECTS, UPLOADS, STAGE):
        d.mkdir(parents=True, exist_ok=True)


def _atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.' + uuid.uuid4().hex[:8] + '.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.replace(path)


def _worker_cmd(stage, *args):
    from mocap.paths import worker_command
    return worker_command(stage, *args)


JOBS = {}      # job_id -> dict
_JOBS_LOCK = threading.Lock()


def _emit(job_id, kind, **kw):
    with _JOBS_LOCK:
        j = JOBS.get(job_id)
        if not j: return
        if kind == 'progress':
            j['progress'] = kw.get('current', 0)
            j['message'] = kw.get('message', '')
            j['total'] = kw.get('total', 1)


def run_pipeline(job_id, video_path):
    proj_root = PROJECTS / job_id
    proj_root.mkdir(parents=True, exist_ok=True)

    dst_video = proj_root / 'input.mp4'
    shutil.copy2(str(video_path), str(dst_video))

    import cv2
    cap = cv2.VideoCapture(str(dst_video))
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 100
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = max(cap.get(cv2.CAP_PROP_FPS), 1)
    cap.release()
    n_frames = min(n, 1800)

    state = {
        'version': 1, 'workflow': 'exmr', 'model_version': 3,
        'pipeline': {'model': 'exmr'},
        'frames': n_frames, 'width': w, 'height': h,
        'start': 0.0, 'end': float(n) / fps if fps else 60.0,
        'fps': fps,
    }
    _atomic_json(proj_root / 'project.json', state)

    stages = ('exmr_preprocess', 'body', 'hand', 'exmr')
    try:
        for i, stage in enumerate(stages):
            _emit(job_id, 'progress', current=i*25, total=100, message=f'Stage {i+1}/4: {stage}')
            req_file = STAGE / f'{job_id}_{stage}.json'
            err_file = STAGE / f'{job_id}_{stage}_err.log'
            _atomic_json(req_file, {'phase': 'all', 'jobs': [
                {'project': str(proj_root), 'result': 'auto', 'force': False}
            ]})
            cmd = _worker_cmd('exmr_batch', '--request', str(req_file))
            with open(err_file, 'w', encoding='utf-8', errors='replace') as ef:
                proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=ef, cwd=str(ROOT))
            if proc.returncode != 0:
                ef.seek(0)
                raise RuntimeError(f'[{stage}] rc={proc.returncode}: {ef.read()}')
            pj = proj_root / 'project.json'
            if pj.exists():
                data = json.loads(pj.read_text(encoding='utf-8'))
                stg = data.get('stages', {}).get(stage)
                if stg and stg.get('status') == 'failed':
                    raise RuntimeError(f'Stage {stage} failed: {stg.get("error")}')
        _emit(job_id, 'progress', current=100, total=100, message='Complete!')
        with _JOBS_LOCK:
            JOBS[job_id]['output'] = str(proj_root)
            JOBS[job_id]['status'] = 'done'
    except Exception as e:
        with _JOBS_LOCK:
            JOBS[job_id]['error'] = str(e)
            JOBS[job_id]['status'] = 'failed'
            JOBS[job_id]['finished'] = True
        raise


class Handler(BaseHTTPRequestHandler):
    server_version = 'ExMRSvr/1.0'

    def log_message(self, fmt, *args):
        print(f'[{self.log_date_time_string()}] {fmt % args}', flush=True)

    def _send(self, code, body, ctype='application/json'):
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        if isinstance(body, str): body = body.encode('utf-8')
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET,POST,OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()

    # ── GET ────────────────────────────────────────────────────────
    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip('/') or '/'

        if path == '/' or path == '/index.html':
            self._send(200, STATIC_HTML, 'text/html; charset=utf-8')
            return

        if path == '/health':
            self._send(200, json.dumps({'ok': True, 'uptime_s': round(time.time()-START_TS,1)}))
            return

        if path == '/jobs':
            out = []
            for jid, j in JOBS.items():
                out.append({'job_id': jid, 'status': j.get('status','unknown'),
                            'message': j.get('message',''), 'progress': j.get('progress',0),
                            'total': j.get('total',1), 'finished': j.get('finished',False),
                            'output': j.get('output'), 'error': j.get('error')})
            self._send(200, json.dumps(out))
            return

        m = _RE_STATUS.match(path)
        if m:
            job_id = m.group(1)
            j = JOBS.get(job_id)
            if not j:
                self._send(404, 'Job not found'); return
            self._send(200, json.dumps({
                'job_id': job_id, 'status': j.get('status','unknown'),
                'message': j.get('message',''), 'progress': j.get('progress',0),
                'total': j.get('total',1), 'finished': j.get('finished',False),
                'output': j.get('output'), 'error': j.get('error')
            }))
            return

        m = _RE_DL_FBX.match(path) or _RE_DL_BVH.match(path)
        if m:
            job_id, ext = m.group(1), m.group(2)
            j = JOBS.get(job_id)
            if not j or not j.get('output'):
                self._send(404, 'No result'); return
            proj = Path(j['output'])
            candidates = sorted(proj.rglob(f'*.{ext}'))
            if not candidates:
                self._send(404, f'No .{ext} found')
                return
            fp = candidates[0]
            self.send_response(200)
            ct = mimetypes.guess_type(fp.name)[0] or 'application/octet-stream'
            self.send_header('Content-Type', ct)
            self.send_header('Content-Disposition', f'attachment;filename="{fp.name}"')
            self.send_header('Access-Control-Allow-Origin', '*')
            self.end_headers()
            with open(fp, 'rb') as f: shutil.copyfileobj(f, self.wfile)
            return

        self._send(404, 'Not found')

    # ── POST ───────────────────────────────────────────────────────
    CONTENT_RE = re.compile(r'boundary=(.+)$', re.I)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip('/') or '/'

        if path == '/upload':
            length = int(self.headers.get('Content-Length', 0))
            ctype = self.headers.get('Content-Type', '')
            bm = self.CONTENT_RE.search(ctype)
            if not bm:
                self._send(400, 'Missing boundary'); return
            boundary = bm.group(1).encode()
            parts = self._read_multipart(length, boundary)
            file_part = parts.get('file')
            fname = parts.get('filename', 'upload')
            if not file_part or not fname:
                self._send(400, 'No file'); return
            ext = Path(fname).suffix.lower()
            allowed = {'.mp4','.mov','.avi','.mkv','.webm','.wmv'}
            if ext not in allowed:
                self._send(400, 'Only video files'); return
            if len(file_part) > 4*1024**3:
                self._send(400, 'Too large (>4GB)'); return
            vid_id = uuid.uuid4().hex
            dest = UPLOADS / f'{vid_id}{ext}'
            dest.write_bytes(file_part)
            self._send(200, json.dumps({'id': vid_id, 'name': fname, 'size': len(file_part)}))
            return

        m = _RE_RUN.match(path)
        if m:
            vid_id = m.group(1)
            vid_path = UPLOADS / f'{vid_id}{Path(vid_id).suffix}'
            # Try exact match first, then search
            matches = list(UPLOADS.glob(f'{vid_id}.*'))
            if not matches:
                self._send(404, 'Upload expired'); return
            vid_path = matches[0]
            job_id = uuid.uuid4().hex
            JOBS[job_id] = {'status':'running','progress':0,'total':100,'message':'Queued',
                           'error':None,'output':None,'finished':False}
            threading.Thread(target=run_pipeline, args=(job_id, vid_path), daemon=True).start()
            self._send(200, json.dumps({'job_id': job_id}))
            return

        self._send(404, 'Not found')

    def _read_multipart(self, length, boundary):
        body = self.rfile.read(length)
        parts = {}
        for part in body.split(b'--' + boundary):
            if part.startswith(b'--') or not part: continue
            headers_raw, _, payload = part.partition(b'\r\n\r\n')
            headers = {}
            for line in headers_raw.split(b'\r\n'):
                if b':' in line:
                    k, v = line.split(b':', 1)
                    headers[k.decode().strip().lower()] = v.decode().strip()
            cd = headers.get('content-disposition', '')
            if 'name="file"' in cd:
                fname_h = re.search(r'filename="([^"]+)"', cd)
                parts['file'] = payload.rstrip(b'\r\n')
                parts['filename'] = fname_h.group(1) if fname_h else 'upload'
        return parts


_RE_DL_FBX = re.compile(r'^/dl/fbx/(.+)$')
_RE_DL_BVH = re.compile(r'^/dl/bvh/(.+)$')
_RE_RUN    = re.compile(r'^/run/(.+)$')
_RE_STATUS = re.compile(r'^/status/(.+)$')

if __name__ == '__main__':
    p = argparse.ArgumentParser(description='ExMR Web Server')
    p.add_argument('--host', default='0.0.0.0')
    p.add_argument('--port', type=int, default=8765)
    args = p.parse_args()

    sys.path.insert(0, str(ROOT))
    ensure_dirs()

    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        lan_ip = s.getsockname()[0]
        s.close()
    except Exception:
        lan_ip = 'localhost'

    START_TS = time.time()

    print(f'\n{"="*50}')
    print(f'  ExMR Mocap Web Server')
    print(f'{"="*50}')
    print(f'  Local : http://localhost:{args.port}')
    print(f'  LAN   : http://{lan_ip}:{args.port}')
    print(f'  Port  : {args.port}')
    print(f'  Projects: {PROJECTS.resolve()}')
    print(f'{"="*50}\n')

    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print('\nShutting down...')
        srv.shutdown()
