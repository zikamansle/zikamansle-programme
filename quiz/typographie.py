from PIL import Image,ImageDraw,ImageFont
from pathlib import Path
import struct
base=Path(__file__).parent
def prepare(item):
 theme,q,a,d,e,k,f,g=item
 for i,label in enumerate(['','LE',theme.upper(),q,a,d,e,'A','B','C','?']+list(map(str,range(1,11)))+[[a,d,e]['ABC'.index(k)],'RÉPONSE '+k,f,g,'ZikaTV','LE QUIZ']):
  if not i:continue
  font=ImageFont.truetype(str(base/'fonts/Inter_700Bold.ttf'),220)
  x,y,r,b=font.getbbox(label)
  im=Image.new('L',(r-x+10,b-y+10))
  ImageDraw.Draw(im).text((5-x,5-y),label,255,font=font)
  im=im.crop(im.getbbox())
  w,h=im.size
  if i in (3,4,5,6,21,23,24):
   limit={3:15.85,21:10.8,23:12.9,24:12.9}.get(i,4.39)
   if limit*90*160/w < (45 if i==3 else 37 if i in (23,24) else 39):raise ValueError('Texte trop long : '+label)
  Path('m%d'%i).write_bytes(struct.pack('ii',w,h)+im.tobytes())
