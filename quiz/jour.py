from datetime import datetime,date,timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
import tempfile,subprocess as sp,os,shutil,json,argparse,random,hashlib
from typographie import prepare
root=Path(__file__).resolve().parent
def selection(day,start,n):
 rows=[s.strip().split('|') for s in (root/'questions.txt').read_text(encoding='utf8').splitlines() if s.strip()]
 if len(set(r[1].casefold() for r in rows))!=len(rows): raise ValueError('Questions en double')
 for r in rows:
  if len(r)!=8 or not all(r) or len(set(s.casefold() for s in r[2:5]))!=3 or r[5] not in ('A','B','C'):raise ValueError(r)
 i=(day-start).days*n
 if i<0 or len(rows)<n:raise SystemExit('Date ou banque invalide.')
 random.Random('ZikaTV-quiz-v1').shuffle(rows)
 return [rows[j%len(rows)] for j in range(i,i+n)]
def render(day,start,n,check,out,bank=False,batch=None,batch_size=20):
 items=selection(day,start,n)
 if bank:
  items=[s.strip().split('|') for s in (root/'questions.txt').read_text(encoding='utf8').splitlines() if s.strip()]
 if batch is not None:
  if not bank or batch<1 or batch_size<1:raise ValueError('Lot invalide')
  items=items[(batch-1)*batch_size:batch*batch_size]
  if not items:raise ValueError('Lot vide')
 out.mkdir(parents=True,exist_ok=True)
 with tempfile.TemporaryDirectory(dir=out) as tmp:
  cwd=Path.cwd()
  try:
   os.chdir(tmp)
   shutil.copy(root/'m0','m0')
   if not check:sp.run(['g++','-Ofast','-march=native','-fopenmp','-w',str(root/'plateau.cpp'),'-o','v'],check=True)
   errors=[]
   for number,item in enumerate(items,1):
    try:prepare(item)
    except ValueError as exc:
     if not check:raise
     errors.append(f'{number}: {exc}')
     print(errors[-1],flush=True)
     continue
    print(day,number,item[1],flush=True)
    if check:continue
    key=hashlib.sha256('|'.join(item).encode('utf8')).hexdigest()[:20]
    dest=out/(f'ZikaTV-Quiz-{key}.mp4' if bank else f'Quiz-{day}-{number:02}.mp4')
    if dest.exists():
     if bank:continue
     raise FileExistsError(dest)
    with sp.Popen(['./v'],stdout=sp.PIPE) as p:
     try:
      sp.run('ffmpeg -nostdin -v error -f rawvideo -pix_fmt rgb24 -s 1920x1080 -r 25 -i - -i'.split()+[str(root/'bande.m4a')]+ '-c:a copy -vf scale=1280:720:out_color_matrix=bt709,format=yuv420p -colorspace bt709 -color_trc bt709 -color_primaries bt709 -c:v libx264 -threads 4 -crf 19 -preset veryfast -movflags faststart test.mp4'.split(),stdin=p.stdout,check=True)
     finally:p.stdout.close()
     if p.wait():raise RuntimeError('Rendu incomplet')
    meta=json.loads(sp.check_output('ffprobe -v error -show_streams -of json test.mp4'.split()))['streams']
    if [m['codec_type'] for m in meta]!=['video','audio'] or int(meta[0]['nb_frames'])!=875 or any(abs(float(m['duration'])-35)>.04 for m in meta):raise RuntimeError('Durée ou pistes incorrectes')
    os.link('test.mp4',dest)
    Path('test.mp4').unlink()
   if errors:raise ValueError('\n'.join(errors))
  finally:os.chdir(cwd)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 p.add_argument('--date',type=date.fromisoformat,default=datetime.now(ZoneInfo('Europe/Paris')).date())
 p.add_argument('--debut',type=date.fromisoformat,default=date(2027,1,2))
 p.add_argument('--nombre',type=int,choices=[1,3,6],default=6)
 p.add_argument('--test',action='store_true')
 p.add_argument('--sortie',type=Path,default=root/'exports')
 p.add_argument('--banque',action='store_true')
 p.add_argument('--lot',type=int)
 p.add_argument('--taille-lot',type=int,default=20)
 a=p.parse_args()
 render(a.date,a.debut,a.nombre,a.test,a.sortie.resolve(),a.banque,a.lot,a.taille_lot)
