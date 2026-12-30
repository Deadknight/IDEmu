"""MGU21 laboratory: reuse IDEmu Mgu7Runtime UI/input/console, V18 verified boot bundle.
No native CAFD address assumptions; text coding experiments only. Source V5 always snapshot.
"""
import os, sys, time, json, re, shutil, socket, threading, subprocess, hashlib, base64, io, zipfile, traceback, shlex
from pathlib import Path
from datetime import datetime, timezone
from . import runtime, mgu7, coding, mgu21_boot as boot
ROOT=Path(__file__).resolve().parent.parent
ASSETS=ROOT/'mgu21'

def config(): return json.loads((ASSETS/'config.json').read_text())
def image_ready():
    try: boot.choose(Path.home()/'Downloads',config()['v5']); return True
    except Exception: return False

def catalog():
    return json.loads((ASSETS/'coding_inventory.json').read_text())['params']
def choices(p): return list(dict.fromkeys([p['factory_raw']]+p['options_raw']))
def describe(env, env_dir):
    """MGU21 firmware text selectors: G70 metadata is UI reference only; NOT native coding."""
    from . import coding8 as c8
    from . import coding as c6
    extra=env.get('coding',{}).get('extra',{})
    pop={p[0]:p for p in c8.POPULAR}
    rows=[]
    for p in catalog():
        opts=choices(p); n=p['name']; v=extra.get(n,0)
        if type(v) is not int or not 0<=v<len(opts):v=0
        q=pop.get(n)
        area=p['group'].split('.',1)[-1]
        rows.append(dict(name=n,
            label=q[2] if q else c6._humanize(n),
            desc=(q[3]+' — ' if q else '')+'MGU21 firmware text; native CAFD unverified',
            group=area,bits=0,max=len(opts)-1,
            options=[dict(value=i,raw=x,label=c6.value_label(n,x)) for i,x in enumerate(opts)],
            factory=0,value=v,coded=(v!=0),popular=q[1] if q else None))
    groups=sorted({r['group'] for r in rows})
    ords=[q[0] for q in c8.POPULAR if any(r['name']==q[0] for r in rows)]
    pops=list(dict.fromkeys(q[1] for q in c8.POPULAR if q[0] in ords))
    return dict(params=rows,
        groups=[dict(id=g,label=c8.AREA_LABELS.get(g,g.replace('_',' ').title())) for g in groups],
        popular_order=ords,popular_groups=pops,
        backups=coding.list_backups(env_dir),experimental_text=True)

def validate(extra):
    ps={p['name']:p for p in catalog()}; out={}
    for n,v in extra.items():
        if n not in ps or type(v) is not int or not 0<=v<len(choices(ps[n])): raise ValueError('Invalid MGU21 text selection: '+str(n))
        if v:
            if not re.fullmatch(r'[A-Za-z0-9_. +:/()-]{0,100}',choices(ps[n])[v]):raise ValueError('Unsupported text literal: '+n)
            out[n]=v
    return out

def apply_text_script(env):
    # sed exact lines, count matches, safe enum whitelist. No raw memory writes.
    extra=validate(env.get('coding',{}).get('extra',{})); ps={p['name']:p for p in catalog()}
    lines=['CF=/mnt/dataro/data/hmi8/MGU22_Coding.txt','if [ -f "$CF" ]; then','$B cp "$CF" /tmp/mgu21-factory.txt','ok=1']
    # Test from pristine factory file, rather than V17 hardcoded G20 edits.
    for n,v in sorted(extra.items()):
        value=choices(ps[n])[v]
        if not re.fullmatch(r'[A-Za-z0-9_. +:/()-]{0,100}',value): raise ValueError('Unsupported text literal: '+n)
        pat='^[[:space:]]*"'+n+'"[[:space:]]*:'
        # Values are constrained above, sed delimiter and replacement safe.
        sed='s|\\("'+n+'"[[:space:]]*:[[:space:]]*"\\)[^"]*"|\\1'+value+'"|'
        lines+=['if [ "$($B grep -c '+shlex.quote(pat)+' "$CF")" = 1 ]; then', '$B sed '+shlex.quote(sed)+' "$CF" >/tmp/mgu21-coding-next && $B cp /tmp/mgu21-coding-next "$CF" || ok=0','else ok=0; fi']
    lines+=['if [ "$ok" = 1 ]; then $B echo MGU21_TEXT_EXPERIMENT_WRITTEN=1; $B sha256sum "$CF"; else $B cp /tmp/mgu21-factory.txt "$CF"; $B echo MGU21_TEXT_EXPERIMENT_FAILED=1; fi','fi']
    return '\n'.join(lines)+'\n'

class Mgu21Runtime(mgu7.Mgu7Runtime):
    kind='mgu21'; disp=(2880,960)
    def __init__(self,env_dir,env):
        super().__init__(env_dir,env); self.disp=(2880,960); self._serial_lock=threading.Lock(); self._ready=False; self._report_done=False; self._boot_done=threading.Event(); self._report_lock=threading.Lock(); self._stopping=False
    def snapshot_info(self): return {'valid':False,'size':0,'enabled':False}
    def start(self,cold=False):
        if not image_ready(): raise RuntimeError('V5 LOADER_OK image not available')
        validate(self.env.get('coding',{}).get('extra',{}))
        for d in (self.run,self.logd): os.makedirs(d,exist_ok=True)
        for n in ('frame.rgba','gl.sock','inp.sock','shell.sock'):
            p=Path(self.run)/n
            if p.exists() or p.is_symlink(): p.unlink()
        for n in ('error.txt','last_frame.png','input.log'):
            p=Path(self.logd)/n
            if p.is_file():p.unlink()
        self.state='booting';self.err=None;self.t0=time.time();self.boot_kind='cold';self.stop_ev.clear();self._fm=None;self._lastseq=None;self.coding_blob=None;self.step='Preparing verified MGU21 runtime';self.pct=2
        threading.Thread(target=self._boot_thread,daemon=True).start()
    def _con_write(self,d):
        with self._serial_lock:
            if not self._ready or not self.q or self.q.poll() is not None: raise OSError('Guest console not ready')
            self.q.stdin.write(d);self.q.stdin.flush()
    def guest(self,cmd): self._con_write((cmd+'\n').encode())
    def send_cmd(self,line):
        with open(Path(self.logd)/'input.log','a') as f:f.write('%.3f socket=%s %s\n'%(time.time(),bool(self._inp),line))
        super().send_cmd(line)
    def _console_tail(self):
        try:
            with open(Path(self.logd)/'console.log','rb') as f:
                f.seek(0,2)
                while not self.stop_ev.is_set():
                    d=f.read(65536)
                    if d:
                        if self.mux:self.mux.feed(d)
                    else:time.sleep(.1)
        except OSError:pass
    def _boot_thread(self):
        w=Path(self.logd); r=Path(self.run); files=[]
        try:
            cfg=config(); repo=Path(cfg['original_repo']); src=boot.choose(Path.home()/'Downloads',cfg['v5'])
            bridge={n:repo/'idemu/guest7'/n for n in ('idemu-wl','libEGL.so.1')}
            for n,h in {'idemu-wl':'7b7768631320142f1a724faf652037479965fb33d6ea7226aac4426b09001b44','libEGL.so.1':'1a9daae77287c9b0f6e9e664dc161f4354fdcade241f6b4749b64904aa6a08eb'}.items():
                if hashlib.sha256(bridge[n].read_bytes()).hexdigest()!=h:raise RuntimeError('Unsupported original bridge '+n)
            # IDEMU_MGU21_V21_TOUCH_AND_CODING
            # Keep the verified iDrive7 bridge source unchanged, but use a separate
            # Wayland wl_touch-aware executable for MGU21 only.
            bridge['idemu-wl'] = repo/'mgu21/bin/idemu-wl-touch'
            # IDEMU_MGU21_V28_POINTER_TRACE
            # IDEMU_MGU21_V29_ELF_INTERP
            if hashlib.sha256(bridge['idemu-wl'].read_bytes()).hexdigest() != '642717a8c626a66c8198a1b4e34590594738ed99cf3f0ca290578e9c22c1e041':
                raise RuntimeError('MGU21 wl_touch ELF integrity check failed')
            shim=base64.b64decode(boot.SHIM_B64,validate=True); payload=base64.b64decode(boot.MS_GUEST_B64,validate=True); sb=base64.b64decode(boot.MS_SOURCE_B64,validate=True)
            for data,h in ((shim,boot.SHIM_SHA256),(payload,boot.MS_GUEST_SHA256),(sb,boot.MS_SOURCE_SHA256)):
                if hashlib.sha256(data).hexdigest()!=h:raise RuntimeError('Embedded bundle checksum mismatch')
            pd=r/'bridge';pd.mkdir(exist_ok=True); (pd/'libGLESv2.so.2').write_bytes(payload);bridge['libGLESv2.so.2']=pd/'libGLESv2.so.2'
            with zipfile.ZipFile(io.BytesIO(sb)) as z:
                for n in ('glhost7.c','proto.h','gl_ids.h','gles_guest.c','gl_stubs.inc'): (pd/n).write_bytes(z.read(n))
            source=pd/'glhost7.c';source.write_text(boot.patch_host_v14(boot.patch_host_v13(source.read_text(),False)))
            hb=r/'glhost7'; key=hashlib.sha256(source.read_bytes()+sb).hexdigest(); stamp=r/'bridge.sha'
            if not hb.is_file() or not stamp.is_file() or stamp.read_text()!=key:
                with (w/'host_build.log').open('wb') as f: subprocess.run(['clang','-O2',str(source),'-framework','OpenGL','-o',str(hb)],stdout=f,stderr=subprocess.STDOUT,check=True)
                stamp.write_text(key)
            gs=str(r/'gl.sock'); ins=str(r/'inp.sock'); qemu,flags,_=boot.choose_qemu(repo,'serial',w/'qemu_transport.txt')
            # Keep serial: V18 verified this exact transport. No new QEMU builds.
            script=(ASSETS/'guest_start.sh').read_text(); marker="$B echo '=== V10 START SERVICES (diagnostic root, not systemd) ==='"
            if script.count(marker)!=1:raise RuntimeError('Guest start marker mismatch')
            script=script.replace('export IDEMU_V17_PROFILE=g20lci','export IDEMU_V17_PROFILE=factory',1)
            # Keep proven hardware variant env but use the saved text selection instead of hardcoded edits.
            script=script.replace(marker,apply_text_script(self.env)+'export IDEMU_V17_PROFILE=g20lci\n'+marker,1)
            script=script.replace('while [ "$elapsed" -lt 330 ]; do','while :; do',1)
            v28_end = "$B printf '%s%s\\n' IDEMU_MGU21_ V10_DONE"
            p28 = script.rfind(v28_end)
            if p28 < 0:
                raise RuntimeError('V28 diagnostic end-marker missing')
            script = script[:p28] + ("$B echo '=== MGU21 V28 WAYLAND INPUT TRACE ==='\n"
                                     "$B grep -F '[mgu21-v28]' /tmp/v10-wl.log | $B tail -n 160 || true\n"
                                     "$B echo '=== END MGU21 V28 WAYLAND INPUT TRACE ==='\n") + script[p28:]

            script=script.replace('$B od -An -v -tx1 -N 64 /dev/shm/rawcodingdata 2>&1','$B od -An -v -tx1 /dev/shm/rawcodingdata 2>&1')
            # IDEMU_MGU21_V30_HMI_WAYLAND_TRACE
            # Only the Hmi8 process gets client-side wire tracing. No other service
            # or Wayland compositor behavior changes; all changes are in snapshot RAM.
            _v30_cmd = 'LD_PRELOAD=/tmp/idemu-gl/libidemu-invalidate.so /usr/bin/Hmi8 '
            if script.count(_v30_cmd) != 1:
                raise RuntimeError('V30 expected exactly one Hmi8 launch command')
            script = script.replace(_v30_cmd, 'WAYLAND_DEBUG=client ' + _v30_cmd, 1)
            _v30_end = "$B echo '=== MGU21 V28 WAYLAND INPUT TRACE ==='"
            if script.count(_v30_end) != 1:
                raise RuntimeError('V30 expected V28 diagnostic marker')
            _v30_trace = ("$B echo '=== MGU21 V30 HMI CLIENT WAYLAND EVENTS ==='\n"
                "$B echo V30_CLIENT_POINTER_RECORDS=$($B grep -c 'wl_pointer@' /tmp/v10-hmi.log 2>/dev/null || true)\n"
                "$B echo V30_CLIENT_TOUCH_RECORDS=$($B grep -c 'wl_touch@' /tmp/v10-hmi.log 2>/dev/null || true)\n"
                "$B echo V30_CLIENT_SEAT_RECORDS=$($B grep -c 'wl_seat@' /tmp/v10-hmi.log 2>/dev/null || true)\n"
                # IDEMU_MGU21_V31_CONTROLLER_DIAGNOSTICS
                "$B echo V31_CLIENT_KEYBOARD_RECORDS=$($B grep -c 'wl_keyboard@' /tmp/v10-hmi.log 2>/dev/null || true)\n"
                "$B echo V31_CLIENT_KEY_EVENTS=$($B grep -Ec 'wl_keyboard@[^ ]+\.key\(' /tmp/v10-hmi.log 2>/dev/null || true)\n"
                "$B grep -E 'wl_pointer@|wl_touch@|wl_seat@|wl_keyboard@' /tmp/v10-hmi.log 2>/dev/null | $B tail -n 240 || true\n"
                "$B echo '=== END MGU21 V30 HMI CLIENT WAYLAND EVENTS ==='\n")
            script = script.replace(_v30_end, _v30_trace + _v30_end, 1)
            (w/'v30_wayland_trace.txt').write_text('V30: WAYLAND_DEBUG=client is enabled for Hmi8 only. Check console.log after Stop for V30_CLIENT_POINTER_RECORDS and wl_pointer@*.button events. Pointer messages observed on client do not prove the application processed them. This is NOT a touch fix.\n')

            (w/'guest_start.sh').write_text(script); (w/'tscfix.py').write_text(boot.TSCFIX)
            if shutil.disk_usage(w).free<2*1024**3:raise RuntimeError('Need 2 GiB free for snapshot')
            with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
            cmd=[qemu]+flags+['-M','q35','-cpu','Skylake-Client','-accel','tcg,thread=multi','-smp','4','-m','4G','-kernel',str(src/'bzImage'),'-append','console=ttyS2,115200 earlycon=uart8250,io,0x3e8,115200n8 root=/dev/mmcblk0 rootfstype=ext4 rw rootwait ignore_loglevel nokaslr sdhci_pci.power_default_on=1 init=/idemu-mgu21-probe','-device','sdhci-pci','-drive','if=none,id=sd0,file='+str(src/'root.img').replace(',',',,')+',format=raw,snapshot=on','-device','sd-card,drive=sd0','-display','none','-chardev','socket,id=inp,path='+ins+',server=on,wait=off','-serial','chardev:inp','-chardev','socket,id=gl,path='+gs+',server=on,wait=off','-serial','chardev:gl','-serial','stdio','-monitor','none','-nic','none','-no-reboot','-S','-gdb','tcp:127.0.0.1:'+str(port)]
            (w/'qemu_command.txt').write_text(repr(cmd));lp=w/'console.log';files=[lp.open('wb'),(w/'renderer.log').open('wb'),(w/'tscfix.log').open('wb')]
            self._spawn('q',cmd,stdin=subprocess.PIPE,stdout=files[0],stderr=subprocess.STDOUT)
            self._spawn('gl',[str(hb),gs,str(r)],stdout=files[1],stderr=subprocess.STDOUT,env=dict({k:v for k,v in os.environ.items() if k not in ('IDEMU_V13_LEGACY','IDEMU_V14_NO_SHADER_REPAIR')},GLHOST7_VERBOSE='1'))
            self._spawn('tscfix',[sys.executable,str(w/'tscfix.py'),str(port)],stdout=files[2],stderr=subprocess.STDOUT)
            self.step='Booting x86 Linux';self.pct=10
            end=time.monotonic()+420
            while time.monotonic()<end and not self.stop_ev.is_set():
                text=boot.readprobe(lp)
                if self.q.poll() is not None:raise RuntimeError('QEMU exited before shell')
                if 'IDEMU_MGU21_LIB_PROBE_DONE' in text and re.search(r'(?:^|\n)/ #',text.split('IDEMU_MGU21_LIB_PROBE_DONE',1)[1]):break
                time.sleep(.5)
            else:raise RuntimeError('Bootstrap stopped or timed out')
            if 'IDEMU_MGU21_LOADER_RC=0' not in text:raise RuntimeError('V5 loader verification failed')
            self.step='Uploading verified graphics bridge';self.pct=20
            up=boot.SerialUpload(self.q,lp,w/'upload_verification.tsv');(w/'upload_verification.tsv').write_text('path\tbytes\texpected_sha256\tguest_sha256\tmethod\tresult\n')
            up.batch(['/bin/busybox stty -echo 2>/dev/null || true','/bin/busybox mkdir -p /tmp/idemu-gl','/bin/busybox rm -f /tmp/idemu-gl/verified']);up.put(bytes(range(256)),'/tmp/idemu-gl/transfer_test')
            for n,p in bridge.items():up.put(p.read_bytes(),'/tmp/idemu-gl/'+n)
            up.put(shim,'/tmp/idemu-gl/libidemu-invalidate.so');up.put(script.encode('ascii'),'/tmp/idemu-v10.sh');up.batch([': > /tmp/idemu-gl/verified']);up.send('/bin/busybox sh /tmp/idemu-v10.sh </dev/null &');up.send('/bin/busybox stty echo 2>/dev/null || true')
            if self.stop_ev.is_set():return
            self._ready=True;self.mux=runtime.ConsoleMux(str(r/'shell.sock'),self._con_write);self.mux.start(); threading.Thread(target=self._console_tail,daemon=True).start();self._start_ssh();self._start_sim();threading.Thread(target=self._input_thread,args=(ins,),daemon=True).start()
            self.step='Starting Hmi8; manual interaction after first screen';self.pct=45
            while not self.stop_ev.is_set():
                if self._stopping:time.sleep(.2);continue
                if self.q.poll() is not None or self.gl.poll() is not None:raise RuntimeError('QEMU/renderer exited; see logs')
                if self.state=='booting':
                    fr=self.frame_rgba()
                    if fr and fr[3]!=fr[3][:4]*(fr[1]*fr[2]):self.state='running';self.pct=100;self.step='';self._mark('running')
                    else:self.pct=min(95,45+int((time.time()-self.t0)/4))
                if re.search(r'^IDEMU_MGU21_V10_DONE\s*$',boot.readprobe(lp),re.M):raise RuntimeError('Guest startup/Hmi8 exited; see console.log')
                # Do not end the session when the screen is static. User stops it.
                time.sleep(.3)
        except Exception as e:
            if not self.stop_ev.is_set() and not self._stopping:
                self.err=str(e);self.state='error';(w/'error.txt').write_text(traceback.format_exc());self._kill_children();self.report()
        finally:
            for f in files:f.close()
            self._boot_done.set()
    def _kill_children(self):
        self._ready=False
        with self._inp_lock:
            if self._inp:
                try:self._inp.close()
                except OSError:pass
                self._inp=None
        super()._kill_children()
    def stop(self):
        if self.state=='stopped':return
        self._stopping=True
        try:
            if self._ready and self.q and self.q.poll() is None:
                self.guest(': > /tmp/idemu-gl/finish')
                end=time.monotonic()+15
                while time.monotonic()<end:
                    if 'IDEMU_MGU21_V10_DONE' in boot.readprobe(Path(self.logd)/'console.log'):break
                    time.sleep(.25)
        except Exception:pass
        try:
            png,seq=self.screen_png()
            if png:(Path(self.logd)/'last_frame.png').write_bytes(png)
        except Exception:pass
        super().stop();self._boot_done.wait(5);self.report()
    def report(self):
        with self._report_lock:
            if self._report_done:return
            stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ');dest=Path.home()/'Downloads'/('MGU21_V20_IDEMU_REPORT_'+stamp+'.zip')
            with zipfile.ZipFile(dest,'w',zipfile.ZIP_DEFLATED) as z:
                for p in Path(self.logd).iterdir():
                    if p.is_file() and not p.is_symlink() and p.suffix in ('.log','.txt','.tsv','.sh','.png'):
                        if p.stat().st_size<=24*1024**2:z.write(p,p.name)
                        else:
                            with p.open('rb') as f:head=f.read(1024**2);f.seek(-8*1024**2,2);tail=f.read()
                            z.writestr(p.name,head+b'\n[TRUNCATED]\n'+tail)
                z.writestr('environment.json',json.dumps(self.env,indent=2));z.writestr('result.txt','Native coding unverified; text experiment only.\nError: '+str(self.err)+'\n')
            with zipfile.ZipFile(dest) as z:
                if z.testzip():raise RuntimeError('Report CRC error')
            self._report_done=True;print('REPORT_ZIP='+str(dest),flush=True)
