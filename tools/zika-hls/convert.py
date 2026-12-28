#!/usr/bin/env python3
"""ZikaTV isolated hosted runner. Media stays in temporary disk; no artifacts or logs of content."""
import os, sys, json, math, struct, hashlib, subprocess, tempfile, pathlib, urllib.request, urllib.parse, shutil, time
BASE='https://zikamansle-tv-hls-preview.zikamansle.workers.dev/_conversion/'
AUD='zikatv-hls-conversion'

def token():
    url=os.environ['ACTIONS_ID_TOKEN_REQUEST_URL']+'&audience='+urllib.parse.quote(AUD)
    req=urllib.request.Request(url,headers={'Authorization':'Bearer '+os.environ['ACTIONS_ID_TOKEN_REQUEST_TOKEN']})
    with urllib.request.urlopen(req,timeout=20) as r:return json.load(r)['value']
def request(path,method='GET',data=None,download=None,on_bytes=None):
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
        raise RuntimeError(f'{e.code}: {msg}') from None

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
        for line in proc.stdout:
            key,sep,value=line.strip().partition('=')
            if sep and key=='out_time_us':
                try:report('encoding',min(99,max(0,int(int(value)/1000000/duration*100))))
                except (ValueError,ZeroDivisionError):pass
        code=proc.wait()
        if code:raise subprocess.CalledProcessError(code,cmd)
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

def normalize(source,folder,canonical,job,report):
    p=probe(source);streams=p['streams'];v=next(s for s in streams if s['codec_type']=='video');audio=any(s['codec_type']=='audio' for s in streams)
    raw=max(float(p['format']['duration']),float(v.get('duration') or 0));blocks=math.ceil(raw/.32);duration=blocks*.32
    if duration<.32 or duration>4*3600:raise ValueError('Durée du média non prise en charge')
    rate=min(2200,int(job['size']*8*.88/duration/1000)-128)
    if rate<250:raise ValueError('Source trop petite pour normalisation sans surstockage')
    inp=['-i',str(source)];audio_map=['-map','0:a:0'] if audio else ['-map','1:a:0']
    if not audio:inp+=['-f','lavfi','-i','anullsrc=r=48000:cl=stereo']
    vf='fps=25:start_time=0,scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1,tpad=stop_mode=clone:stop=-1,trim=end_frame='+str(blocks*8)+',settb=1/25,setpts=N,setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709'
    af=('loudnorm=I=-28:TP=-2:LRA=11,' if audio else '')+'aresample=48000,apad,atrim=end_sample='+str(blocks*15360-1024)+',asettb=1/48000,asetpts=N'
    run_progress(['ffmpeg','-hide_banner','-v','error','-y',*inp,'-map','0:v:0',*audio_map,'-vf',vf,'-af',af,'-c:v','libx264','-preset','veryfast','-profile:v','main','-level:v','3.1','-pix_fmt','yuv420p','-g','96','-keyint_min','96','-sc_threshold','0','-bf','0','-refs','1','-b:v',f'{rate}k','-maxrate','5000k','-bufsize','10000k','-video_track_timescale','12800','-c:a','aac','-ar','48000','-ac','2','-b:a','128k','-f','hls','-hls_time','3.84','-hls_segment_type','fmp4','-hls_playlist_type','vod','-hls_fmp4_init_filename','init.mp4','-hls_segment_filename',str(folder/'s%06d.m4s'),str(folder/'index.m3u8')],duration,report)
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

def main():
    data=request('claim','POST',{});job=data.get('job')
    if not job:print('Aucune conversion en attente.',flush=True);return False
    path=job['jobId']+'/'
    report=make_reporter(path)
    try:
        with tempfile.TemporaryDirectory(prefix='zika-hls-') as name:
            folder=pathlib.Path(name);source=folder/'source.mp4';canonical=folder/'canonical.mp4';report('download',0,True);request(path+'source',download=source,on_bytes=lambda n:report('download',100*n/job['size']));report('download',100,True);request(path+'init',download=canonical)
            if source.stat().st_size!=job['size']:raise ValueError('Téléchargement source incomplet')
            packed,clip,offsets=normalize(source,folder,canonical,job,report);request(path+'begin','POST',{'size':packed.stat().st_size})
            with packed.open('rb') as f:
                n=0
                while chunk:=f.read(8*1024*1024):
                    n+=1;request(path+'part?n='+str(n),'PUT',chunk)
            request(path+'finish','POST',{'clip':clip,'offsets':offsets});print('Conversion HLS validée et catalogue mis à jour.')
            return True
    except Exception as e:
        msg=str(e) if isinstance(e,(RuntimeError,ValueError)) else 'Encodage ou publication interrompu.'
        # Continue with other queued media only after the current claim was released.
        request(path+'fail','POST',{'error':msg})
        print(msg,file=sys.stderr,flush=True);return True
if __name__=='__main__':
    # Drain the existing queue, rather than relying on delayed GitHub cron events.
    # Leave headroom for the workflow's 180-minute hard timeout.
    deadline=time.monotonic()+120*60
    while time.monotonic()<deadline:
        if not main():break
