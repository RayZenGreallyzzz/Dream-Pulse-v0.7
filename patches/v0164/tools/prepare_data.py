"""Private audio preparation; never commit sources or output clips.
Candidate cuts are not certified speech, and no automatic approval is made.
"""
import argparse, csv, hashlib, io, json, math, shutil, wave, zipfile
from pathlib import Path
import numpy as np

RATE = 24000
PREFIX = 'dream-voice-references/'
VOICES = {'dream_ref_hello':'hello.wav','dream_ref_calm':'calm.wav',
          'dream_ref_weather':'weather.wav','dream_ref_long':'long.wav'}
FIELDS = ['voice_id','clip','split','seconds','start_seconds','rms_dbfs',
          'peak_dbfs','clipped_fraction','sha256','approved','notes']

def sha(blob): return hashlib.sha256(blob).hexdigest()

def pcm(blob):
    with wave.open(io.BytesIO(blob), 'rb') as w:
        if (w.getnchannels(),w.getsampwidth(),w.getframerate(),w.getcomptype()) != (1,2,RATE,'NONE'):
            raise ValueError('Expected mono PCM16 24 kHz WAV')
        return np.frombuffer(w.readframes(w.getnframes()),dtype='<i2').copy()

def wav_bytes(samples):
    buffer=io.BytesIO()
    with wave.open(buffer,'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes(np.asarray(samples,dtype='<i2').tobytes())
    return buffer.getvalue()

def candidates(samples, start, end):
    # Time-disjoint candidates. Holdout is chosen BEFORE segmentation.
    pos=start
    while end-pos >= 2*RATE:
        if end-pos <= 7*RATE: cut=end
        else:
            lo=pos+3*RATE; hi=min(pos+7*RATE,end-2*RATE)
            cut=min(range(lo,hi+1,RATE//10),
                    key=lambda x: float(np.mean(samples[x-600:x+600].astype(np.float32)**2)))
        y=samples[pos:cut]
        x=y.astype(np.float64)/32768
        rms=float(np.sqrt(np.mean(x*x)))
        if rms >= 0.005: yield pos,y,rms
        pos=cut

def prepare(source, out):
    out=Path(out)
    if out.exists(): raise FileExistsError(out)
    records=[]; summary={}
    with zipfile.ZipFile(source) as z:
        manifest=json.loads(z.read(PREFIX+'manifest.json'))
        entries={v['id']:v for v in manifest['voices']}
        if set(entries)!=set(VOICES): raise ValueError('Expected exactly four voice IDs')
        data={}
        for vid,name in VOICES.items():
            blob=z.read(PREFIX+name)
            if entries[vid]['file']!=name or sha(blob)!=entries[vid]['sha256']:
                raise ValueError('Source hash or identity mismatch: '+vid)
            data[vid]=pcm(blob)
    out.mkdir(parents=True)
    for vid,samples in data.items():
        split=int(len(samples)*.8)
        stats={'source_seconds':round(len(samples)/RATE,3),'train_candidate_seconds':0.,'holdout_candidate_seconds':0.,'approved_seconds':0.}
        for part,lo,hi in [('train',0,split),('holdout',split,len(samples))]:
            for i,(start,y,rms) in enumerate(candidates(samples,lo,hi)):
                rel=f'{vid}/{part}/{i:03d}.wav'; path=out/rel
                path.parent.mkdir(parents=True,exist_ok=True)
                blob=wav_bytes(y); path.write_bytes(blob)
                x=y.astype(np.float64)/32768
                secs=round(len(y)/RATE,3)
                records.append(dict(voice_id=vid,clip=rel,split=part,seconds=secs,
                   start_seconds=round(start/RATE,3),rms_dbfs=round(20*math.log10(rms),2),
                   peak_dbfs=round(20*math.log10(max(float(np.max(abs(x))),1e-9)),2),
                   clipped_fraction=round(float(np.mean(abs(x)>=.999)),5),
                   sha256=sha(blob),approved='no',notes='Check single dry speaking voice; no music, other voices, singing or reverb.'))
                stats[part+'_candidate_seconds']+=secs
        summary[vid]={k:round(v,3) for k,v in stats.items()}
    with (out/'review.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=FIELDS);writer.writeheader();writer.writerows(records)
    report={'format':'dream-pulse-neural-candidates-v1','all_approved':False,
            'method':'energy-based cut candidates, not voice separation or ASR',
            'counts':len(records),'voices':summary,'recommended_train_seconds_per_voice':600,
            'training_ready':False}
    (out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return report

def export_approved(review_dir, out, min_seconds=600, voice=None):
    root=Path(review_dir).resolve(); out=Path(out)
    if out.exists(): raise FileExistsError(out)
    if min_seconds < 1: raise ValueError('Positive minimum required')
    if voice is not None and voice not in VOICES: raise ValueError('Unknown voice identity')
    selected = (voice,) if voice else tuple(VOICES)
    accepted={v:[] for v in selected}; seen=set(); hashes=set()
    with (root/'review.csv').open(encoding='utf-8-sig',newline='') as f:
        for row in csv.DictReader(f):
            if row['approved'].strip().lower()!='yes': continue
            v=row['voice_id']; part=row['split']; rel=Path(row['clip'])
            if v not in VOICES or part not in ('train','holdout') or rel.parts[:2]!=(v,part) or len(rel.parts)!=3:
                raise ValueError('Invalid clip identity or partition')
            if v not in selected: continue
            p=(root/rel).resolve()
            if not p.is_relative_to(root) or p in seen: raise ValueError('Duplicate or unsafe clip path')
            seen.add(p); blob=p.read_bytes()
            digest=sha(blob)
            if digest!=row['sha256']: raise ValueError('Clip checksum mismatch')
            if digest in hashes: raise ValueError('Duplicate audio across approved clips')
            hashes.add(digest)
            secs=len(pcm(blob))/RATE
            accepted[v].append((part,p,secs))
    summary={v:{p:round(sum(s for q,_,s in rows if q==p),3) for p in ('train','holdout')} for v,rows in accepted.items()}
    failures=[v for v,a in summary.items() if a['train']<min_seconds or a['holdout']<2]
    if failures: raise ValueError('Insufficient approved audio: '+json.dumps({v:summary[v] for v in failures}))
    files = []
    out.mkdir(parents=True)
    for v,rows in accepted.items():
        for part,p,_ in rows:
            dest=out/v/part/p.name; dest.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(p,dest)
            files.append({'voice_id':v,'split':part,'clip':dest.relative_to(out).as_posix(),'sha256':sha(dest.read_bytes())})
    report={'format':'dream-pulse-neural-approved-v1','training_seconds':summary,'minimum_seconds':min_seconds,
            'manual_approval':True,'training_performed':False,'files':files}
    (out/'training_manifest.json').write_text(json.dumps(report,indent=2)+'\n')
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__); s=p.add_subparsers(dest='command',required=True)
    a=s.add_parser('prepare');a.add_argument('--source',type=Path,required=True);a.add_argument('--out',type=Path,required=True)
    a=s.add_parser('export');a.add_argument('--review-dir',type=Path,required=True);a.add_argument('--out',type=Path,required=True);a.add_argument('--min-seconds',type=float,default=600);a.add_argument('--voice',choices=tuple(VOICES))
    a=p.parse_args(); print(json.dumps(prepare(a.source,a.out) if a.command=='prepare' else export_approved(a.review_dir,a.out,a.min_seconds,a.voice),ensure_ascii=False,indent=2))
if __name__=='__main__': main()
