#!/usr/bin/env python3
"""Offline French subtitle generation and ASS rendering helpers; never log dialogues."""
import argparse, json, pathlib, re, subprocess, textwrap, os, sys, tempfile

def timecode(ms):
    h, rem=divmod(ms, 3600000); m, rem=divmod(rem,60000); s, ms=divmod(rem,1000)
    return f'{h:02d}:{m:02d}:{s:02d},{ms:03d}'

def ass_time(ms):
    cs=(ms+5)//10; h,rem=divmod(cs,360000);m,rem=divmod(rem,6000);s,cs=divmod(rem,100)
    return f'{h}:{m:02d}:{s:02d}.{cs:02d}'

def parse_srt(s):
    def ms(t):
        h,m,s,frac=map(int,re.split('[:,]',t));return ((h*60+m)*60+s)*1000+frac
    out=[]
    for b in re.split(r'\n\s*\n',s.strip().replace('\r\n','\n')):
        lines=b.split('\n')
        m=re.fullmatch(r'(\d{2}:\d{2}:\d{2},\d{3}) --> (\d{2}:\d{2}:\d{2},\d{3})',lines[1])
        if not m:raise ValueError('Sous-titre SRT non normalisé')
        start,end=map(ms,m.groups())
        if start>=end or end>14400000:raise ValueError('Horodatage hors limites')
        text='\n'.join(lines[2:]);out.append((start,end,text))
    if not out:raise ValueError('Aucun sous-titre')
    return out

def ass(path, captions):
    s=captions['style'];font=s['font']
    if font not in ['DejaVu Sans','Liberation Sans','DejaVu Serif']:raise ValueError('Police invalide')
    def color(h,alpha='00'):
        if not re.fullmatch(r'#[0-9A-Fa-f]{6}',h):raise ValueError('Couleur invalide')
        return '&H'+alpha+h[5:7]+h[3:5]+h[1:3]
    size=int(s['size']); outline=int(s['outline']); margin=int(s['margin'])
    if not 18<=size<=60 or not 0<=outline<=5 or not 10<=margin<=160:raise ValueError('Style invalide')
    align=8 if s['position']=='top' else 2
    mode=s['background'];border=3 if mode=='box' else 1;shadow=2 if mode=='shadow' else 0
    # Box mode uses outline colour as the opaque/translucent background.
    edge=color(s['outlineColor'],'35' if mode=='box' else '00')
    header=f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1280
PlayResY: 720
WrapStyle: 0
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},{size},{color(s['color'])},{color(s['color'])},{edge},&H80000000,0,0,0,0,100,100,0,0,{border},{outline},{shadow},{align},64,64,{margin},1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    # Avoid any user text being interpreted as an ASS override tag.
    events=[]
    for start,end,t in parse_srt(captions['srt']):
        t=t.replace('\\','＼').replace('{','｛').replace('}','｝').replace('\n',r'\N')
        events.append(f'Dialogue: 0,{ass_time(start)},{ass_time(end)},Default,,0,0,0,,{t}')
    pathlib.Path(path).write_text(header+'\n'.join(events)+'\n',encoding='utf-8')

def generation(source,out):
    from faster_whisper import WhisperModel
    with tempfile.TemporaryDirectory(prefix='zikatv-audio-') as name:
        audio=pathlib.Path(name)/'audio.wav'
        subprocess.run(['ffmpeg','-nostdin','-v','error','-y','-i',str(source),'-map','0:a:0','-vn','-ac','1','-ar','16000','-c:a','pcm_s16le',str(audio)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=1200)
        model=WhisperModel('small',device='cpu',compute_type='int8',cpu_threads=min(4,os.cpu_count() or 2))
        segments,info=model.transcribe(str(audio),beam_size=3,vad_filter=True,task='transcribe')
        language=info.language
        if language not in ('fr','en'):
            segments,info=model.transcribe(str(audio),language=language,beam_size=3,vad_filter=True,task='translate')
        data=[]
        for seg in segments:
            t=seg.text.strip()
            if t:data.append((max(0,int(seg.start*1000)),int(seg.end*1000),t))
            print('PROGRESS '+str(min(69,5+int(seg.end/max(info.duration,1)*64))),flush=True)
        if not data:raise ValueError('Aucun dialogue détecté')
        if language!='fr':
            import argostranslate.package as pkg
            import argostranslate.translate as tr
            installed=pkg.get_installed_packages()
            if not any(x.from_code=='en' and x.to_code=='fr' for x in installed):
                pkg.update_package_index()
                package=next((x for x in pkg.get_available_packages() if x.from_code=='en' and x.to_code=='fr'),None)
                if package is None:raise RuntimeError('Modèle de traduction anglais-français indisponible')
                pkg.install_from_path(package.download())
            translated=[]
            for n,(a,b,t) in enumerate(data):
                t=tr.translate(t,'en','fr').strip()
                if t:translated.append((a,b,t))
                print('PROGRESS '+str(70+int(28*(n+1)/len(data))),flush=True)
            data=translated
        # Keep the original dialogue intervals, and wrap text for editing/readability.
        cues=[]
        for a,b,t in data:
            if b<=a:continue
            t=' '.join(t.split())
            if not t:continue
            lines=textwrap.wrap(t,width=45)
            count=(len(lines)+1)//2
            for i in range(count):
                st=a+round((b-a)*i/count);en=a+round((b-a)*(i+1)/count)
                if en>st:cues.append((st,en,'\n'.join(lines[i*2:i*2+2])))
        if not cues:raise ValueError('Aucun sous-titre généré')
        srt='\n\n'.join(f'{i+1}\n{timecode(a)} --> {timecode(b)}\n{t}' for i,(a,b,t) in enumerate(cues))+'\n'
        if len(srt)>400000:raise ValueError('Sous-titres trop volumineux')
        pathlib.Path(out).write_text(json.dumps({'srt':srt,'language':language},ensure_ascii=False),encoding='utf-8')
        print('PROGRESS 99',flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('source');p.add_argument('out');args=p.parse_args()
    try:generation(args.source,args.out)
    except Exception as e:
        print('Génération impossible : '+type(e).__name__,file=sys.stderr);sys.exit(1)
