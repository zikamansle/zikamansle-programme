#!/usr/bin/env python3
"""Read silent-film title cards only; preserve source video/audio. OCR + French draft."""
import argparse, csv, difflib, io, json, math, os, pathlib, re, subprocess, tempfile
import numpy as np
from PIL import Image, ImageOps

W,H,FPS=640,360,4
def timestamp(ms):
    h,rem=divmod(ms,3600000);m,rem=divmod(rem,60000);s,ms=divmod(rem,1000)
    return f'{h:02d}:{m:02d}:{s:02d},{ms:03d}'

def candidate(frame):
    # Work in the central area, excluding film/telecine borders.
    crop=frame[18:H-18,75:W-75]
    median=float(np.median(crop))
    # Also handle black print on a light title card.
    a=255-crop if median>155 else crop
    lo=float(np.percentile(a,35)); hi=float(np.percentile(a,99))
    if hi-lo<35:return None
    mask=a>max(120,lo+(hi-lo)*.62)
    density=float(mask.mean())
    dark=float((a<lo+(hi-lo)*.32).mean())
    if not (.0025<=density<=.32 and dark>=.50):return None
    # Compare thresholded title-card shapes instead of film grain/flicker.
    return mask[::2,::2],density

def similar(a,b):
    # Legacy silent-film transfers may jump a few pixels between frames.
    return float(np.mean(a!=b))<=.055

def scan_groups(source,duration):
    cmd=['ffmpeg','-v','error','-nostdin','-i',str(source),'-map','0:v:0','-an','-sn',
         '-vf',f'fps={FPS}:start_time=0,scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,format=gray',
         '-f','rawvideo','-pix_fmt','gray','pipe:1']
    p=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    n=0;group=None;size=W*H
    try:
        while True:
            data=p.stdout.read(size)
            if not data:break
            if len(data)!=size:raise ValueError('Image OCR tronquée')
            frame=np.frombuffer(data,dtype=np.uint8).reshape((H,W))
            c=candidate(frame)
            if c is None:
                if group is not None and n-group[0]>=3:yield group[0],n,group[2]
                group=None
            else:
                mask,density=c
                if group is not None and similar(mask,group[1]):
                    # Keep a representative high-contrast frame; clip transitions excluded.
                    if n-group[0]==2 or density>group[3]*1.12:
                        group=(group[0],group[1],frame.copy(),density)
                else:
                    if group is not None and n-group[0]>=3:yield group[0],n,group[2]
                    group=(n,mask.copy(),frame.copy(),density)
            n+=1
            if n%120==0:print('PROGRESS '+str(min(65,5+int((n/FPS)/max(duration,1)*60))),flush=True)
        if group is not None and n-group[0]>=3:yield group[0],n,group[2]
        if p.wait(timeout=30):raise ValueError('Décodage des intertitres interrompu')
    finally:
        if p.poll() is None:p.kill();p.wait()

def ocr_frame(frame):
    crop=frame[12:H-12,65:W-65]
    # Convert white-on-black cards to dark text on a light background.
    if float(np.median(crop))<155:crop=255-crop
    img=ImageOps.autocontrast(Image.fromarray(crop))
    img=img.resize((img.width*2,img.height*2),Image.Resampling.LANCZOS)
    buf=io.BytesIO();img.save(buf,format='PNG');data=buf.getvalue()
    best=None
    for psm in (6,11):
        proc=subprocess.run(['tesseract','stdin','stdout','-l','eng','--psm',str(psm),'tsv'],
                            input=data,capture_output=True,timeout=25)
        if proc.returncode:continue
        groups={};confs=[]
        for row in csv.DictReader(io.StringIO(proc.stdout.decode('utf-8','replace')),delimiter='\t'):
            t=(row.get('text') or '').strip()
            try:c=float(row.get('conf','-1'))
            except ValueError:continue
            if not t or c<25:continue
            groups.setdefault((row['block_num'],row['par_num'],row['line_num']),[]).append(t)
            if any(x.isalpha() for x in t):confs.append((c,len(t)))
        text=' '.join(' '.join(t) for t in groups.values()).strip()
        letters=sum(x.isalpha() for x in text)
        if not confs or letters<3:continue
        confidence=sum(c*n for c,n in confs)/sum(n for _,n in confs)
        words=re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?",text)
        if confidence<48 or not words or letters/max(1,len(text))<.45:continue
        if len(words)==1 and (confidence<78 or len(words[0])<4):continue
        score=confidence+min(18,math.log2(1+letters)*3)
        if best is None or score>best[0]:best=(score,text,confidence)
        if confidence>=84 and letters>=12:break
    return (best[1],round(best[2])) if best else None

def collect(source,duration):
    cards=[]
    for a,b,frame in scan_groups(source,duration):
        # End timestamps refer to the first non-card sample. Resolution: 250 ms.
        start=round(a*1000/FPS);end=min(round(duration*1000),round(b*1000/FPS))
        if end-start<750:continue
        r=ocr_frame(frame)
        if not r:continue
        text,conf=r
        normalized=lambda x:re.sub(r'[^a-z0-9]','',x.lower())
        if cards and start-cards[-1]['end']<=750 and difflib.SequenceMatcher(None,normalized(text),normalized(cards[-1]['original'])).ratio()>=.8:
            cards[-1]['end']=end
            if conf>cards[-1]['confidence']:cards[-1].update(original=text,confidence=conf)
        else:
            cards.append({'start':start,'end':end,'original':text,'confidence':conf})
        if len(cards)>800:raise ValueError('Trop de candidats OCR, contrôle manuel nécessaire')
    return cards

def translator():
    import argostranslate.package as pkg
    import argostranslate.translate as tr
    if not any(x.from_code=='en' and x.to_code=='fr' for x in pkg.get_installed_packages()):
        pkg.update_package_index()
        package=next((x for x in pkg.get_available_packages() if x.from_code=='en' and x.to_code=='fr'),None)
        if package is None:raise RuntimeError('Modèle anglais-français indisponible')
        pkg.install_from_path(package.download())
    return lambda text:tr.translate(text,'en','fr').strip()


def generate(source,out,ocr_only=False):
    info=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','json',str(source)]))
    duration=float(info['format']['duration'])
    cards=collect(source,duration)
    if not cards:raise ValueError('Aucun intertitre détecté. Vérification manuelle indispensable.')
    print('PROGRESS 70',flush=True)
    import textwrap
    def write_result(pending):
        cues=[]
        output_cards=[]
        for i,card in enumerate(cards):
            c=dict(card)
            c['translated']='' if pending else c.get('translated','')
            text=c['original'] if pending else c['translated']
            lines=textwrap.wrap(' '.join(text.split()),width=43)
            cues.append(f'{i+1}\n{timestamp(c["start"])} --> {timestamp(c["end"])}\n'+'\n'.join(lines))
            output_cards.append(c)
        warning='OCR automatique : contrôler chaque panneau et les éventuels intertitres non détectés.'
        if pending:warning='Textes originaux préservés ; traduire en français avant conversion. '+warning
        if len(cards)<10 and duration>1800:warning='Peu de panneaux détectés : résultat probablement incomplet, vérification intégrale indispensable. '+warning
        doc={'srt':'\n\n'.join(cues)+'\n','language':'en','ocrCards':output_cards,'warning':warning,'translationPending':pending}
        if len(json.dumps(doc,ensure_ascii=False))>400000:raise ValueError('Résultat OCR volumineux')
        pathlib.Path(out).write_text(json.dumps(doc,ensure_ascii=False),encoding='utf-8')
    # Preserve the recognized text before attempting a network-dependent model.
    write_result(True)
    if not ocr_only:
        try:
            translate=translator()
            for i,card in enumerate(cards):
                fr=translate(card['original'])
                if not fr:raise ValueError('Traduction vide')
                card['translated']=fr
                print('PROGRESS '+str(70+int(28*(i+1)/len(cards))),flush=True)
            write_result(False)
        except Exception as e:
            print('Traduction automatique indisponible : '+type(e).__name__+' ; OCR préservé.',flush=True)
    print('PROGRESS 99',flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('source');p.add_argument('out');p.add_argument('--ocr-only',action='store_true');args=p.parse_args()
    try:generate(args.source,args.out,args.ocr_only)
    except Exception as e:
        print('OCR échoué : '+type(e).__name__,flush=True);raise SystemExit(1)
