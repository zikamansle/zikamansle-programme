#!/usr/bin/env python3
"""ZikaTV: rotate the converted local quiz bank without moving any programme slot."""
import argparse, copy, datetime as dt, json, os, re, uuid, hashlib
from collections import Counter
from zoneinfo import ZoneInfo

TZ=ZoneInfo("Europe/Paris")
FIRST=dt.date(2027,1,2)
BANK=re.compile(r"^ZikaTV-Quiz-[a-f0-9]{20}$",re.I)
GEN=re.compile(r"^ident-(?:jingle-[1-4]|prisme-v3|signature-v3|pulse-v3)$")
UNIT=4096
DAY_TICKS=86400*12800
CAT="hls-unified-test/v2/production-catalog.json"
ARCH="regie-programmation/v1/archives.json"
BUCKET="zikamansle-tv"
MEDIA="regie-programmation/v1/mediatheque/"
BACKUP="regie-programmation/v1/backups/quiz-rotation/"
def ident(e):return e if isinstance(e,str) else e["id"]
def normal(k):return {"id":k,"cinema":False}
def paris(ms):return dt.datetime.fromtimestamp(ms/1000,TZ)
def instant(d):return int(dt.datetime.combine(d,dt.time(),TZ).timestamp()*1000)
def ticks(seq,m):return sum(m[ident(x)]["ticks"]["video"] for x in seq)
def units(x,m):return m[ident(x)]["ticks"]["video"]//UNIT
def segs(seq,m):return sum(len(m[ident(x)]["segments"]) for x in seq)
def at(cfg,e):return paris(cfg["epoch"]+e["tick"]/12.8)
def local_seconds(t):return t.hour*3600+t.minute*60+t.second

def bank(cfg):
    q=sorted([x for x in cfg["clips"] if BANK.fullmatch(x["title"])],key=lambda x:x["title"])
    if len(q)!=215 or len({x["title"] for x in q})!=215 or any(not x["validated"] or x["ticks"]["video"]!=110*UNIT for x in q):
        raise ValueError("Banque incomplète ou différente des 215 quiz HLS validés")
    return q

def filler(m):
    gen=sorted(x["id"] for x in m.values() if GEN.fullmatch(x["id"]) and x["validated"])
    out={0:[]}
    for l in range(1,4):
        for v in list(out.values()):
            if len(v)!=l-1:continue
            for k in gen:
                if v and v[-1]==k:continue
                t=sum(units(x,m) for x in v)+units(k,m)
                if t<=85 and t not in out:out[t]=v+[k]
    return out

def safe_kind(x,daycounts,after,before):
    k=x["id"]; title=x["title"]
    if x.get("bulletin") or x.get("presentation")=="cinema":return None
    if GEN.fullmatch(k):
        if after and (after.get("bulletin") or after.get("duration",0)>=600):return None
        return 0
    if k.startswith("ident-cartouche-v3-") and daycounts[k]>=4 and not re.search("cinoche|concours-photo|partenaire|voeu|voeux|bonne-annee",k,re.I):return 10
    # Prefer the repeated old local quiz itself, or a redundant generic festival promo.
    if title=="Quiz de Mansle":return 1
    if daycounts[k]>=2 and 35.2<=x.get("duration",0)<=62 and x["category"] in {"musique","danse","promotion","territoire","humour","autre"} and not re.search(r"^\d{13}-|^read\b|prévention|prevention|santé|sante|cancer|alcool|danger|enfance|secours|harcèlement|harcelement|sécurité|securite|dépistage|depistage|campagne|spot|don du sang|route|adot|ekinox|partenaire|bonne année|voeux|vœux|cinoche|annonce.*film|pré.séance|parrain|billetterie|deux jours|une ville|festival.*programme",title,re.I):return 18
    return None

DAILY=8
LAST=FIRST+dt.timedelta(days=(215-1)//DAILY)
def allocation(ids,d):
    # The first 30 quiz passages are already booked (three per day for ten days).
    # Retain them and use the unallocated videos to fill the additional five slots.
    i=(d-FIRST).days
    if i<0:return []
    if i<10:return ids[i*3:i*3+3]+ids[30+i*5:30+(i+1)*5]
    start=80+(i-10)*DAILY
    return ids[start:start+DAILY]

def quiz_times(cfg,events,d,bankset,m):
    out=[]
    for e in events:
        clock=cfg["epoch"]+e["tick"]/12.8
        for v in e["sequence"]:
            if ident(v) in bankset and paris(clock).date()==d:out.append(local_seconds(paris(clock)))
            clock+=m[ident(v)]["ticks"]["video"]/12.8
    return sorted(out)
def choose(cfg,events,d,target,window,m,fine,now,existing=(),min_gap=3600):
    daycounts=Counter(ident(x) for e in events for x in e["sequence"])
    lo,hi,mid=window;best=None
    for e in events:
        start=at(cfg,e)
        if start.timestamp()*1000<now+120000 or re.search(r"ZikaCinoche|ZikaKids|réveillon|nouvel an|après séance",e["name"],re.I):continue
        if any(isinstance(v,dict) and v.get("cinema") for v in e["sequence"]):continue
        q=e["sequence"]; offsets=[];clock=cfg["epoch"]+e["tick"]/12.8
        candidates=[]
        for i,v in enumerate(q):
            x=m[ident(v)];t=paris(clock);offsets.append(clock)
            cost=safe_kind(x,daycounts,m[ident(q[i+1])] if i+1<len(q) else None,m[ident(q[i-1])] if i else None)
            if t.date()==d and cost is not None and not (isinstance(v,dict) and v.get("cinema")):
                candidates.append((i,cost,units(v,m),clock))
            clock+=x["ticks"]["video"]/12.8
        for ai,first in enumerate(candidates):
            sec=local_seconds(paris(first[3]))
            if not lo<=sec<hi or any(abs(sec-x)<min_gap for x in existing):continue
            # Two neighbouring duplicate cartouches leave an exact, small raccord.
            pairs=[(first,)]
            for second in candidates[ai+1:]:
                if second[3]-first[3]>90*60*1000:break
                between=q[first[0]+1:second[0]]
                if any(isinstance(x,dict) and x.get("cinema") for x in between):continue
                pairs.append((first,second))
                for third in candidates[candidates.index(second)+1:]:
                    if third[3]-first[3]>90*60*1000:break
                    pairs.append((first,second,third))
            for group in pairs:
                total=sum(x[2] for x in group)
                if total<110 or total-110 not in fine:continue
                # Preserve at least two passes for repetitive cartouches/promos.
                removed=Counter(ident(q[x[0]]) for x in group)
                if any(daycounts[k]-n<(2 if k.startswith("ident-cartouche-v3-") else 1) and m[k]["title"]!="Quiz de Mansle" and not GEN.fullmatch(k) for k,n in removed.items()):continue
                fill=fine[total-110]
                score=abs(local_seconds(paris(first[3]))-mid)/60+sum(x[1] for x in group)+len(fill)*4+(group[-1][3]-first[3])/60000/5
                if best is None or score<best[0]:best=(score,e,group,fill,first[3])
    if not best:return None
    _,e,group,fill,when=best
    q=e["sequence"];inds={x[0] for x in group};first=min(inds)
    old=[ident(q[i]) for i in sorted(inds)]
    replacement=[normal(target)]+[normal(x) for x in fill]
    out=[]
    for i,x in enumerate(q):
        if i==first:out.extend(replacement)
        if i not in inds:out.append(x)
    assert ticks(q,m)==ticks(out,m)
    e["sequence"]=out
    return {"date":str(d),"slot":at(cfg,e).strftime("%H:%M"),"name":e["name"],"quiz":target,"start":int(when),"removed":old,"fill":fill,"fraction":first/max(1,len(q))}

def extend_fallback(cfg,events,through,m,now,default_slots):
    # The last event is the recurring 24-hour template. Never rewrite its already aired loop.
    anchor=events[-1];base=copy.deepcopy(anchor)
    if base["name"]!="Conducteur quotidien" or ticks(base["sequence"],m)!=DAY_TICKS:return
    while at(cfg,events[-1]).date()<=through:
        a=events[-1];date=at(cfg,a).date();t=a["tick"];s=a["seq"]
        if at(cfg,a).strftime("%H:%M")!="00:00" or instant(date+dt.timedelta(days=1))-instant(date)!=86400000:
            break
        if cfg["epoch"]+t/12.8<now+120000:
            # Keep the active repeating anchor intact; insert a fresh future daily anchor.
            events.append({**copy.deepcopy(base),"seq":s+segs(base["sequence"],m),"tick":t+DAY_TICKS})
            continue
        template=base["sequence"];parts=[];begin=0;elapsed=0;bounds={int(h)*3600+int(mm)*60:name for slot,name in default_slots for h,mm in [slot.split(":")]}
        for i,x in enumerate(template):
            if i and elapsed/12800 in bounds:
                parts.append(template[begin:i]);begin=i
            elapsed+=m[ident(x)]["ticks"]["video"]
        parts.append(template[begin:])
        if len(parts)!=len(bounds):parts=[template]
        events.pop()
        for part in parts:
            label=bounds.get((t-a["tick"])//12800,"Journée ZikaTV")
            events.append({**copy.deepcopy(a),"name":label,"sequence":copy.deepcopy(part),"tick":t,"seq":s})
            t+=ticks(part,m);s+=segs(part,m)
        events.append({**copy.deepcopy(base),"tick":t,"seq":s})

def plan(cfg,archive,now):
    q=bank(cfg);ids=[x["id"] for x in q];bankset=set(ids);m={x["id"]:x for x in cfg["clips"]}
    initial=cfg.get("quizRotation",{}).get("daily")!=DAILY
    cfg["quizRotation"]={"daily":DAILY,"first":str(FIRST),"last":str(LAST)}
    for x in q:x["category"]="quiz"
    events=cfg["control"]["events"];today=paris(now).date()
    if today<FIRST:raise ValueError("Date avant début de rotation")
    end=min(today+dt.timedelta(days=2),LAST)
    if initial:
        end=min(max(end,at(cfg,events[-1]).date()-dt.timedelta(days=1)),today+dt.timedelta(days=9),LAST)
    defaults=[(p["slot"],p["name"]) for p in archive["playlists"] if not p.get("date") and p.get("slot")]
    if today<=end:extend_fallback(cfg,events,end,m,now,defaults)
    original={e["tick"]:segs(e["sequence"],m) for e in events}
    bydate={}
    for e in events[:-1]:
        bydate.setdefault(at(cfg,e).date(),[]).append(e)
    log=[]
    fine=filler(m)
    for i in range(max(0,(end-today).days+1)):
        d=today+dt.timedelta(days=i);ev=bydate.get(d,[])
        wanted=allocation(ids,d)
        already={ident(x) for e in ev for x in e["sequence"] if ident(x) in bankset}
        foreign=already-set(wanted)
        if foreign:raise ValueError(f"{d}: quiz déjà programmés hors rotation, aucun écrasement.")
        for k in wanted:
            if k in already:continue
            existing=quiz_times(cfg,ev,d,bankset,m)
            # Fill the largest unserved gaps; prefer 08:00–23:00 and avoid
            # consecutive quizzes, cinema, youth slots and special events.
            r=None
            for gap in (75*60,60*60,45*60,30*60):
                bounds=sorted([7*3600,23*3600+30*60]+existing)
                windows=sorted([(max(8*3600,a+gap),min(23*3600,b-gap),(a+b)//2) for a,b in zip(bounds,bounds[1:])],key=lambda w:w[1]-w[0],reverse=True)
                for w in windows:
                    if w[1]<=w[0]:continue
                    r=choose(cfg,ev,d,k,w,m,fine,now,existing,gap)
                    if r:break
                if r:break
            if not r:
                # The children's block or a film may occupy the morning or evening.
                # A safe slot just before 08:00 or just after 23:00 is better than a cut.
                for gap in (75*60,60*60,45*60,30*60):
                    bounds=sorted([6*3600,24*3600]+existing)
                    windows=sorted([(max(7*3600,a+gap),min(23*3600+30*60,b-gap),(a+b)//2) for a,b in zip(bounds,bounds[1:])],key=lambda w:w[1]-w[0],reverse=True)
                    for w in windows:
                        if w[1]<=w[0]:continue
                        r=choose(cfg,ev,d,k,w,m,fine,now,existing,gap)
                        if r:break
                    if r:break
            if r:
                hh=paris(r["start"]).strftime("%H:%M")
                if r["slot"]=="00:00" and hh>="06:00":
                    r["slot"]=max((slot for slot,_ in defaults if slot<=hh),default="00:00")
                log.append(r);already.add(k)
            else:print(f"ATTENTION {d} : pas de raccord sûr pour {k}",flush=True)
    shift=0
    for e in events:
        e["seq"]+=shift
        shift+=segs(e["sequence"],m)-original[e["tick"]]
    if any(b["seq"]<=a["seq"] or b["tick"]<=a["tick"] for a,b in zip(events,events[1:])):raise ValueError("Chronologie non monotone")
    # Verify all altered day slots keep exactly aligned anchors.
    for a,b in zip(events,events[1:]):
        if cfg["epoch"]+a["tick"]/12.8>=now+120000:
            if a["tick"]+ticks(a["sequence"],m)!=b["tick"] or a["seq"]+segs(a["sequence"],m)!=b["seq"]:
                raise ValueError(f"Raccord futur invalide: {a['name']}")
    # As in the existing playout controller, keep the current anchor and all future anchors.
    # The public HLS seek window is four minutes; fifteen minutes of safety avoids compiling months of expired slots.
    if not initial and len(events)>180:
        keep=max((i for i,e in enumerate(events) if cfg["epoch"]+e["tick"]/12.8<now-900000),default=0)
        if keep>0:cfg["control"]["events"]=events[keep:]
    return log,q

def update_archive(archive,log,cfg,now):
    m={x["id"]:x for x in cfg["clips"]}
    for r in log:
        matching=[p for p in archive["playlists"] if p.get("date")==r["date"] and p.get("slot")==r["slot"]]
        if not matching:
            base=next((p for p in archive["playlists"] if not p.get("date") and p.get("slot")==r["slot"]),None)
            if not base:continue
            p={**copy.deepcopy(base),"id":str(uuid.uuid4()),"date":r["date"]}
            archive["playlists"].append(p)
        elif len(matching)==1:p=matching[0]
        else:continue
        items=p["items"];source=m[r["quiz"]].get("sourceId") or r["quiz"]
        if source in items or r["quiz"] in items:continue
        positions=[]
        for k in r["removed"]:
            names={k,m[k].get("sourceId")}
            matches=[i for i,x in enumerate(items) if x in names and i not in positions]
            if matches:positions.append(min(matches,key=lambda i:abs(i-r["fraction"]*len(items))))
        at=min(positions) if positions else min(len(items),round(r["fraction"]*len(items)))
        for i in sorted(positions,reverse=True):items.pop(i)
        items[at:at]=[source]+r["fill"]
        if len(items)>250:raise ValueError("Créneau d’archive trop long")
        p["updatedAt"]=now
    if log:archive["revision"]=str(uuid.uuid4())

def run():
    import boto3
    from botocore.config import Config
    p=argparse.ArgumentParser();p.add_argument("--dry-run",action="store_true");args=p.parse_args()
    client=boto3.client("s3",endpoint_url="https://"+os.environ["R2_ACCOUNT_ID"]+".r2.cloudflarestorage.com",region_name="auto",aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],config=Config(retries={"max_attempts":4,"mode":"standard"}))
    def read(key):
        o=client.get_object(Bucket=BUCKET,Key=key);raw=o["Body"].read();return json.loads(raw),o["ETag"],raw
    def put(key,obj,etag):
        client.put_object(Bucket=BUCKET,Key=key,Body=json.dumps(obj,ensure_ascii=False,separators=(",",":")).encode(),ContentType="application/json",IfMatch=etag)
    cfg,ce,raw=read(CAT);archive,ae,araw=read(ARCH)
    now=int(dt.datetime.now(dt.timezone.utc).timestamp()*1000)
    log,q=plan(cfg,archive,now)
    update_archive(archive,log,cfg,now)
    print(f"{len(q)} quiz validés ; {len(log)} nouveaux passages :",flush=True)
    for r in log:print(r["date"],paris(r["start"]).strftime("%H:%M:%S"),r["quiz"],r["name"],flush=True)
    if args.dry_run:return
    # Preserve both previous objects before conditional writes.
    tag=dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")+"-"+uuid.uuid4().hex[:8]
    for key,body in [("catalogue",raw),("archives",araw)]:
        client.put_object(Bucket=BUCKET,Key=BACKUP+tag+"-"+key+".json",Body=body,ContentType="application/json",IfNoneMatch="*")
    if json.loads(araw)!=archive:put(ARCH,archive,ae)
    if json.loads(raw)!=cfg:put(CAT,cfg,ce)
    for x in q:
        key=MEDIA+x["sourceId"]
        try:o=client.head_object(Bucket=BUCKET,Key=key);meta=o.get("Metadata",{});etag=o["ETag"]
        except client.exceptions.ClientError as exc:
            if exc.response.get("ResponseMetadata",{}).get("HTTPStatusCode")!=404:raise
            meta={};etag=None
        if meta.get("section")=="Quiz":continue
        meta={**meta,"section":"Quiz","label":meta.get("label","")}
        client.put_object(Bucket=BUCKET,Key=key,Body=b"",Metadata=meta,**({"IfMatch":etag} if etag else {"IfNoneMatch":"*"}))
    cc,_,_=read(CAT);aa,_,_=read(ARCH)
    assert all(x["category"]=="quiz" for x in bank(cc))
    print("Classement Quiz vérifié ; sauvegardes R2 :",tag,flush=True)
    assert cc["control"]["events"]==cfg["control"]["events"]
    if log:assert aa["revision"]==archive["revision"]
    print("Conducteur et médiathèque enregistrés.",flush=True)
if __name__=="__main__":run()
