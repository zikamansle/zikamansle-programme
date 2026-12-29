#!/usr/bin/env python3
"""ZikaTV isolated hosted runner. Media stays in temporary disk; no artifacts or logs of content."""
import os, sys, json, math, struct, hashlib, subprocess, tempfile, pathlib, urllib.request, urllib.parse, urllib.error, shutil, time, threading, selectors
BASE='https://zikamansle-tv-hls-preview.zikamansle.workers.dev/_conversion/'
AUD='zikatv-hls-conversion'

def token():
    url=os.environ['ACTIONS_ID_TOKEN_REQUEST_URL']+'&audience='+urllib.parse.quote(AUD)
    req=urllib.request.Request(url,headers={'Authorization':'Bearer '+os.environ['ACTIONS_ID_TOKEN_REQUEST_TOKEN']})
    with urllib.request.urlopen(req,timeout=20) as r:return json.load(r)['value']
class RetryableError(RuntimeError): pass

def request_once(path,method='GET',data=None,download=None,on_bytes=None):
    headers={'Authorization':'Bearer '+token(),'User-Agent':'ZikaTV-HLS-Converter/1.0 (+https://tv.zikamansle.fr/)'}
    if isinstance(data,dict):data=json.dumps(data,separators=(',',':')).encode();headers['Content-Type']='application/json'
    elif data is not None:headers['Content-Type']='application/octet-stream'
    req=urllib.request.Request(BASE+path,data=data,headers=headers,method=method)
    try:
        with urllib.request.urlopen(req,timeout=15 if path.endswith('/progress') else 180) as r:
            if download:
                with open(download,'wb') as f:
                    if on_bytes is None:shutil.copyfileobj(r,f,1024*1024)
                    else:
                        count=0
                        while chunk:=r.read(1024*1024):
                            f.write(chunk);count+=len(chunk);on_bytes(count)
                return None
            return json.load(r)
    except urllib.error.HTTPError as e:
        raw=e.read(1500).decode('utf-8','replace')
        try:msg=json.loads(raw).get('error','Requête refusée')
        except Exception:msg='Réponse non JSON '+str(e.headers.get('Content-Type'))+' / '+str(e.headers.get('Server'))+' / '+raw[:220].replace('\n',' ')
        kind=RetryableError if e.code in (408,425,429,500,502,503,504) or (e.code==409 and any(s in msg for s in ('Conflit de conversion','Catalogue modifié pendant la publication','Index de publication à récupérer'))) else RuntimeError
        raise kind(f'{e.code}: {msg}') from None

def request(path,method='GET',data=None,download=None,on_bytes=None):
    for attempt in range(5):
        try:return request_once(path,method,data,download,on_bytes)
        except (RetryableError,urllib.error.URLError,TimeoutError,ConnectionError, OSError) as exc:
            if attempt==4:raise RetryableError(str(exc)) from exc
            time.sleep(min(20,2**attempt))
        
def heartbeat(path,stop):
    while not stop.wait(45):
        try:request(path+'heartbeat','POST',{})
        except Exception as exc:print('Heartbeat temporairement indisponible : '+str(exc)[:160],file=sys.stderr,flush=True)

def run(cmd):
    subprocess.run(cmd,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
def make_reporter(path):
    last_phase=None;last_stamp=-100;last_value=None
    def report(phase,percent=None,force=False):
        nonlocal last_phase,last_stamp,last_value
        now=time.monotonic()
        if percent is not None:percent=max(0,min(100,int(percent)))
        if not force and phase==last_phase and now-last_stamp<15:return
        last_phase,last_stamp,last_value=phase,now,percent
        try:request(path+'progress','POST',{'phase':phase,'progress':percent})
        except Exception:pass  # Telemetry must never interrupt a valid conversion.
    return report

def run_progress(cmd,duration,report):
    report('encoding',0,True)
    with subprocess.Popen([cmd[0],'-progress','pipe:1','-nostats',*cmd[1:]],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,bufsize=1) as proc:
        # Watchdog: an encoder with no output for 8 minutes is not left hanging.
        with selectors.DefaultSelector() as selector:
            selector.register(proc.stdout,selectors.EVENT_READ)
            last=time.monotonic()
            try:
                while True:
                    if not selector.select(timeout=10):
                        if proc.poll() is not None:break
                        if time.monotonic()-last>480:raise RetryableError('FFmpeg ne répond plus depuis 8 min')
                        continue
                    line=proc.stdout.readline()
                    if not line:break
                    last=time.monotonic()
                    key,sep,value=line.strip().partition('=')
                    if sep and key=='out_time_us':
                        try:report('encoding',min(99,max(0,int(int(value)/1000000/duration*100))))
                        except (ValueError,ZeroDivisionError):pass
                code=proc.wait(timeout=30)
                if code:raise subprocess.CalledProcessError(code,cmd)
            finally:
                if proc.poll() is None:proc.kill()
    report('encoding',100,True)

def probe(path):
    return json.loads(subprocess.check_output(['ffprobe','-v','error','-show_format','-show_streams','-show_data','-of','json',str(path)]))
def boxes(b,start=0,end=None):
    end=len(b) if end is None else end;pos=start
    while pos+8<=end:
        n,typ=struct.unpack_from('>I4s',b,pos);head=8
        if n==1:n=struct.unpack_from('>Q',b,pos+8)[0];head=16
        if n==0:n=end-pos
        if n<head or pos+n>end:raise ValueError('Boîte MP4 tronquée')
        yield typ,pos+head,pos+n;pos+=n
    if pos!=end:raise ValueError('Fin MP4 non alignée')
def u32(b,p):return struct.unpack_from('>I',b,p)[0]
def track(b,start,end):
    ts=None;duration=None;track_id=None;default=None;count=0
    for k,a,z in boxes(b,start,end):
        flags=u32(b,a)&0xffffff
        if k==b'tfhd':
            track_id=u32(b,a+4);p=a+8
            if flags&1:p+=8
            if flags&2:p+=4
            if flags&8:default=u32(b,p)
        elif k==b'tfdt':ts=struct.unpack_from('>Q' if b[a] else '>I',b,a+4)[0]
        elif k==b'trun':
            count=u32(b,a+4);p=a+8
            if flags&1:p+=4
            first_flags=None
            if flags&4:first_flags=u32(b,p);p+=4
            if track_id==1 and first_flags is not None and first_flags&0x10000:raise ValueError('Fragment non indépendant')
            duration=0
            for i in range(count):
                if flags&0x100:duration+=u32(b,p);p+=4
                else:
                    if default is None:raise ValueError('Durée absent')
                    duration+=default
                if flags&0x200:p+=4
                if flags&0x400:p+=4
                if flags&0x800:p+=4
    if track_id not in (1,2) or ts is None or not duration or not count:raise ValueError('Piste fragment non valide')
    return track_id,ts,duration

def analyze(b):
    out={};mdat=False
    for k,a,z in boxes(b):
        if k==b'mdat':mdat=True
        if k==b'moof':
            for k2,a2,z2 in boxes(b,a,z):
                if k2==b'traf':
                    i,t,d=track(b,a2,z2);out[i]=(t,d)
    if set(out)!={1,2} or not mdat:raise ValueError('Segment audio/vidéo incomplet')
    return out

def normalize(source,folder,canonical,job,report,captions=None):
    p=probe(source);streams=p['streams'];v=next(s for s in streams if s['codec_type']=='video');audio=any(s['codec_type']=='audio' for s in streams)
    raw=max(float(p['format']['duration']),float(v.get('duration') or 0));blocks=math.ceil(raw/.32);duration=blocks*.32
    if duration<.32 or duration>4*3600:raise ValueError('Durée du média non prise en charge')
    rate=min(2200,int(job['size']*8*.88/duration/1000)-128)
    compact=rate<250
    audio_rate=128
    if compact:
        budget=int(job['size']*8*.85/duration/1000)-6
        audio_rate=80 if budget>=270 else 64 if budget>=190 else 48
        rate=budget-audio_rate
        if rate<65:raise ValueError(f'Débit source insuffisant pour un rendu lisible ({rate} kb/s vidéo disponibles, durée {duration:.2f}s)')
    inp=['-i',str(source)];audio_map=['-map','0:a:0'] if audio else ['-map','1:a:0']
    if not audio:inp+=['-f','lavfi','-i','anullsrc=r=48000:cl=stereo']
    vf='fps=25:start_time=0,scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1,tpad=stop_mode=clone:stop=-1,trim=end_frame='+str(blocks*8)+',settb=1/25,setpts=N,setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709'
    if captions:
        from subtitle_text import ass
        captions_file=folder/'captions.ass';ass(captions_file,captions)
        vf+=',ass='+str(captions_file)
    af=('loudnorm=I=-28:TP=-2:LRA=11,' if audio else '')+'aresample=48000,apad,atrim=end_sample='+str(blocks*15360-1024)+',asettb=1/48000,asetpts=N'
    encode=['ffmpeg','-hide_banner','-v','error','-y',*inp,'-map','0:v:0',*audio_map,'-vf',vf,'-af',af,'-c:v','libx264','-preset','veryfast','-profile:v','main','-level:v','3.1','-pix_fmt','yuv420p','-g','96','-keyint_min','96','-sc_threshold','0','-bf','0','-refs','1','-b:v',f'{rate}k','-maxrate','5000k','-bufsize','10000k','-video_track_timescale','12800','-c:a','aac','-ar','48000','-ac','2','-b:a',f'{audio_rate}k','-f','hls','-hls_time','3.84','-hls_segment_type','fmp4','-hls_playlist_type','vod','-hls_fmp4_init_filename','init.mp4','-hls_segment_filename',str(folder/'s%06d.m4s'),str(folder/'index.m3u8')]
    run_progress(encode,duration,report)
    report('validation',None,True)
    def sig(p):return [(s['codec_name'],s.get('codec_tag_string'),s.get('time_base'),s.get('extradata'),s.get('width'),s.get('height'),s.get('sample_rate'),s.get('channels')) for s in probe(p)['streams']]
    if sig(folder/'init.mp4')!=sig(canonical):raise ValueError('Profil audio/vidéo incompatible avec le flux continu')
    return pack(folder,canonical,job)

def pack(folder,canonical,job):
    packed=folder/'packed.mp4';segments=[];objects=[];offsets={};vt=at=0;bundle=bytearray();index=0
    with packed.open('wb') as out:
        out.write(canonical.read_bytes())
        def flush():
            nonlocal bundle,index
            if not bundle:return
            name=f'b{index:05d}.bin';offsets[name]=out.tell();out.write(bundle);objects.append({'file':name,'size':len(bundle),'sha256':hashlib.sha256(bundle).hexdigest()});bundle=bytearray();index+=1
        files=sorted(folder.glob('s*.m4s'))
        if not files:raise ValueError('Aucun fragment HLS')
        for f in files:
            b=f.read_bytes();parts=analyze(b);(v,vd),(a,ad)=parts[1],parts[2]
            if v!=vt or a!=at or not vd or vd%512 or ad%1024 or vd>51200:raise ValueError(f'Chronologie audio/vidéo non continue ({f.name}: vidéo {v}/{vt}+{vd}, audio {a}/{at}+{ad})')
            if len(bundle)+len(b)>8*1024*1024:flush()
            segments.append({'file':f'b{index:05d}.bin','offset':len(bundle),'length':len(b),'duration':vd/12800,'video':vt,'audio':at,'audioTicks':ad});bundle.extend(b);vt+=vd;at+=ad
        flush()
    if vt*48000!=at*12800:raise ValueError(f'Durées audio et vidéo différentes (vidéo {vt/12800:.3f}s, audio {at/48000:.3f}s)')
    if packed.stat().st_size>job['size']:raise ValueError('La conversion dépasserait la taille de la source')
    clip={'id':job['id'][:-4],'sourceId':job['id'],'signature':job['signature'],'validated':True,'duration':vt/12800,'ticks':{'video':vt,'audio':at},'segments':segments,'objects':objects,'bytes':sum(x['size'] for x in objects)}
    # Decode both ends with the original canonical initialization, before replacing anything.
    for f in [files[0],files[-1]]:
        sample=folder/'validation.mp4';sample.write_bytes(canonical.read_bytes()+f.read_bytes());run(['ffmpeg','-v','error','-xerror','-i',str(sample),'-map','0:v:0','-map','0:a:0','-f','null','-'])
    return packed,clip,offsets

def ensure_ffmpeg():
    # Claim work first; no expensive APT setup when the queue is empty.
    if shutil.which('ffmpeg') and shutil.which('ffprobe'):return
    print('Préparation FFmpeg pour le média attribué.',flush=True)
    try:
        apt=['sudo','apt-get','-o','Acquire::Retries=2','-o','Acquire::http::Timeout=30']
        subprocess.run(apt+['update','-qq'],check=True,timeout=240)
        subprocess.run(apt+['install','-y','ffmpeg'],check=True,timeout=360)
    except (subprocess.CalledProcessError,subprocess.TimeoutExpired,OSError) as exc:
        raise RetryableError('Installation FFmpeg interrompue ; reprise automatique') from exc
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):raise RetryableError('FFmpeg indisponible après installation')

def main():
    data=request('claim','POST',{});job=data.get('job')
    if not job:
        delay=data.get('retryAfter',0)
        if delay:print(f'File en reprise automatique dans {delay}s.',flush=True);time.sleep(min(60,delay));return True
        print('Aucune conversion en attente.',flush=True);return False
    path=job['jobId']+'/'
    report=make_reporter(path)
    stop=threading.Event(); thread=threading.Thread(target=heartbeat,args=(path,stop),daemon=True);thread.start()
    print('Conversion démarrée : '+job['id'],flush=True)
    try:
        ensure_ffmpeg()
        with tempfile.TemporaryDirectory(prefix='zika-hls-') as name:
            folder=pathlib.Path(name);source=folder/'source.mp4';canonical=folder/'canonical.mp4';report('download',0,True);request(path+'source',download=source,on_bytes=lambda n:report('download',100*n/job['size']));report('download',100,True);request(path+'init',download=canonical)
            if source.stat().st_size!=job['size']:raise ValueError('Téléchargement source incomplet')
            captions=request(path+'captions') if job.get('subtitle') else None
            packed,clip,offsets=normalize(source,folder,canonical,job,report,captions);request(path+'begin','POST',{'size':packed.stat().st_size})
            with packed.open('rb') as f:
                n=0
                while chunk:=f.read(8*1024*1024):
                    n+=1;request(path+'part?n='+str(n),'PUT',chunk)
            request(path+'finish','POST',{'clip':clip,'offsets':offsets});print('Conversion HLS validée et catalogue mis à jour.',flush=True)
            return True
    except Exception as e:
        msg=str(e) if isinstance(e,(RuntimeError,ValueError)) else 'Encodage ou publication interrompu.'
        # Continue with other queued media only after the current claim was released.
        retryable=isinstance(e,(RetryableError,TimeoutError,ConnectionError,subprocess.TimeoutExpired,OSError))
        result=request(path+'fail','POST',{'error':msg,'retryable':retryable})
        print(('Nouvel essai automatique : ' if result.get('retry') else 'Échec explicite : ')+msg,file=sys.stderr,flush=True);return True
    finally:
        stop.set();thread.join(timeout=2)

def subtitle_main():
    data=request('subtitles/claim','POST',{'supportsIntertitles':True,'supportsOCRFallback':True});job=data.get('job')
    if not job:return False
    path='subtitles/'+urllib.parse.quote(job['id'],safe='')+'/'
    stop=threading.Event()
    def beat():
        while not stop.wait(45):
            try:request(path+'progress','POST',{})
            except Exception:pass
    thread=threading.Thread(target=beat,daemon=True);thread.start()
    try:
        # Dependencies and model weights are installed only upon explicit generation request.
        # Jobs remain isolated on the existing hosted runner and no paid API is called.
        ocr=job.get('mode')=='intertitles'
        envroot=pathlib.Path(os.environ.get('RUNNER_TEMP',tempfile.gettempdir()))/(('zikatv-ocr-only-venv' if job.get('ocrOnly') else 'zikatv-intertitles-venv') if ocr else 'zikatv-subtitle-venv')
        python=envroot/'bin'/'python'
        if not python.exists():subprocess.run([sys.executable,'-m','venv',str(envroot)],check=True,timeout=120)
        marker=envroot/'subtitle-dependencies-v1'
        if not marker.exists():
            packages=(['numpy>=1.26,<3','Pillow>=10,<14']+([] if job.get('ocrOnly') else ['argostranslate>=1.9.6,<2'])) if ocr else ['faster-whisper>=1.1,<2','argostranslate>=1.9.6,<2']
            subprocess.run([str(python),'-m','pip','install','--disable-pip-version-check','--quiet',*packages],check=True,timeout=1200)
            marker.touch()
        if ocr:
            if not shutil.which('tesseract'):
                subprocess.run(['sudo','apt-get','update','-qq'],check=True,timeout=300)
                subprocess.run(['sudo','apt-get','install','-y','tesseract-ocr','tesseract-ocr-eng'],check=True,timeout=600)
        with tempfile.TemporaryDirectory(prefix='zika-subtitle-') as name:
            folder=pathlib.Path(name);source=folder/'source.mp4';result=folder/'captions.json'
            request(path+'source',download=source)
            if source.stat().st_size!=job['size']:raise ValueError('Téléchargement source incomplet')
            request(path+'progress','POST',{'progress':5})
            command=[str(python),str(pathlib.Path(__file__).with_name('subtitle_ocr.py' if ocr else 'subtitle_text.py')),str(source),str(result)]
            if ocr and job.get('ocrOnly'):command.append('--ocr-only')
            # Heartbeats continue throughout the bounded transcription job.
            last=0
            with subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True) as proc:
                deadline=time.monotonic()+150*60
                with selectors.DefaultSelector() as sel:
                    sel.register(proc.stdout,selectors.EVENT_READ)
                    try:
                        while time.monotonic()<deadline:
                            if not sel.select(timeout=10):
                                if proc.poll() is not None:break
                                continue
                            line=proc.stdout.readline()
                            if not line:break
                            if line.startswith('PROGRESS '):
                                try:
                                    value=int(line.split()[1])
                                    if value>=last+5:request(path+'progress','POST',{'progress':value});last=value
                                except (ValueError,RetryableError):pass
                        if time.monotonic()>=deadline:raise RetryableError('Génération trop longue')
                        if proc.wait(timeout=30):raise ValueError('OCR ou traduction impossible' if ocr else 'Transcription ou traduction impossible')
                    finally:
                        if proc.poll() is None:proc.kill()
            request(path+'finish','POST',json.loads(result.read_text(encoding='utf-8')))
        print('Textes OCR ou sous-titres enregistrés. En attente de validation en régie.',flush=True)
    except Exception as e:
        retry=isinstance(e,(RetryableError,TimeoutError,ConnectionError,subprocess.TimeoutExpired,OSError,subprocess.CalledProcessError))
        request(path+'fail','POST',{'error':str(e)[:250] if isinstance(e,(RuntimeError,ValueError)) else 'Installation ou génération interrompue','retryable':retry})
        print('Sous-titrage interrompu ; état enregistré.',flush=True)
    finally:
        stop.set();thread.join(timeout=2)
    return True

if __name__=='__main__':
    # Stop accepting new work before the hard runner timeout; explicitly dispatch
    # another batch if the queue was not drained. Do not rely on cron for handoff.
    deadline=time.monotonic()+180*60
    continuation=True
    mode=sys.argv[1] if len(sys.argv)>1 else '--all'
    if mode not in ('--all','--subtitles-only','--conversion-only'):
        raise SystemExit('Mode de traitement invalide')
    idle_until=None
    while time.monotonic()<deadline:
        if mode!='--subtitles-only' and main():
            idle_until=None
            continue
        if mode!='--conversion-only' and subtitle_main():
            idle_until=None
            continue
        # A short bounded grace period catches an upload/approval arriving just
        # as the queue empties; it does not hold a media lease or cancel jobs.
        if mode!='--subtitles-only':
            if idle_until is None:idle_until=time.monotonic()+60
            if time.monotonic()<idle_until:
                time.sleep(min(15,idle_until-time.monotonic()))
                continue
        continuation=False
        break
    output=os.environ.get('GITHUB_OUTPUT')
    if output:
        with open(output,'a') as f:f.write('continue='+str(continuation).lower()+'\n')
    print('Suite automatique programmée.' if continuation else 'File de conversions traitée.',flush=True)
