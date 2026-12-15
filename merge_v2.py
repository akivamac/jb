"""merge_v2.py: stage dual-reviewed candidates
Verdicts: per chunk file containing lines like
0:ACCEPT
1:REJECT: reason
...
VERDICT 23/30

Convention: for each generated chunk file {name}_{i}.txt, verdicts in
data/_gen/verdicts/{name}_{i}_v1.txt and _v2.txt (dual-review). Staging requires BOTH ACCEPT.

Also dedup against train: first question norm must not exist in train_qs; intra-dedup by sim>0.82.
"""
import hashlib, os, re, sys
from difflib import SequenceMatcher

REPO = os.path.dirname(os.path.abspath(__file__))
BASE_EX = os.path.join(REPO, 'data', 'experts')
GEN = os.path.join(REPO, 'data', '_gen')
VER = os.path.join(GEN, 'verdicts')
os.makedirs(VER, exist_ok=True)

EXPERTS = ['tree','reptiles','fish','knowledge','greeting','emotion','coding','python','cot','horse']
VERDICT_LINE = re.compile(r'^(\d+):(ACCEPT|REJECT)(?::.*)?$')

def norm(s):
    s = s.lower()
    s = re.sub(r'[^a-z0-9\s]', ' ', s)
    return re.sub(r'\s+', ' ', s).strip()

def load_blocks(path):
    blocks=[]; cur=[]
    if not os.path.exists(path): return blocks
    with open(path) as f:
        for line in f:
            line=line.rstrip()
            if not line.strip():
                if cur: blocks.append(cur); cur=[]
            else: cur.append(line.strip())
    if cur: blocks.append(cur)
    return blocks

def first_q(b):
    for x in b:
        if x.startswith('User: '): return x[6:]
    return ''

def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            digest.update(chunk)
    return digest.hexdigest()

def _parse_verdict(p):
    digest=None; verdicts={}
    if not os.path.exists(p): return digest,verdicts
    with open(p) as f:
        for line in f:
            line=line.strip()
            if line.startswith('SHA256:'):
                digest=line.partition(':')[2].strip().lower() or None
                continue
            m=VERDICT_LINE.match(line)
            if not m:
                continue
            i=int(m.group(1)); t=m.group(2)
            if t=='REJECT':
                verdicts[i]='REJECT'
            elif verdicts.get(i)!='REJECT':
                verdicts[i]='ACCEPT'
    return digest, verdicts

def read_verdict(p):
    _digest, verdicts = _parse_verdict(p)
    ok={i for i,t in verdicts.items() if t=='ACCEPT'}
    rej=sum(1 for t in verdicts.values() if t=='REJECT')
    return ok,rej

def sim(a,b): return SequenceMatcher(None,a,b).ratio()

def merge_for(name):
    edir = os.path.join(GEN, 'cleaned')
    train_path = os.path.join(BASE_EX, name, f'{name}_train.txt')
    train_qs=set()
    if os.path.exists(train_path):
        with open(train_path) as f:
            for l in f:
                if l.startswith('User: '): train_qs.add(norm(l[6:]))
    # collect candidate cleaned files for this expert? chunks named name_*.txt_clean.txt or name_*.txt
    accepted=[]; missing=[]; stale=[]
    # scan cleaned dir
    cdir = edir
    if not os.path.isdir(cdir):
        return 0, []
    for f in sorted(os.listdir(cdir)):
        if not f.startswith(name+'_') or not f.endswith('.txt'): continue
        # original chunk stem?
        stem = f.replace('_clean.txt','.txt') if '_clean.txt' in f else f
        chunk = stem[:-4]
        v1=os.path.join(VER,f'{chunk}_v1.txt')
        v2=os.path.join(VER,f'{chunk}_v2.txt')
        if not os.path.exists(v1) or not os.path.exists(v2):
            missing.append(chunk); continue
        path_block=os.path.join(cdir,f)
        digest=file_sha256(path_block)
        v1_digest,v1v=_parse_verdict(v1)
        v2_digest,v2v=_parse_verdict(v2)
        if ((v1_digest is not None and v1_digest != digest)
                or (v2_digest is not None and v2_digest != digest)):
            stale.append(chunk); continue
        for i,b in enumerate(load_blocks(path_block)):
            if v1v.get(i)=='ACCEPT' and v2v.get(i)=='ACCEPT':
                accepted.append(b)
    # dedup
    kept=[]; seen=set(); dtrain=dself=0
    for b in accepted:
        nq=norm(first_q(b))
        if nq in train_qs: dtrain+=1; continue
        # intra
        if any(sim(nq,norm(first_q(kb)))>0.82 for kb in kept): dself+=1; continue
        if nq in seen: dself+=1; continue
        seen.add(nq); kept.append(b)
    # Stage reviewed candidates; only merge_dirty_data.py writes train files.
    dirty_path = os.path.join(BASE_EX, name, 'dirty-data.txt')
    if kept:
        os.makedirs(os.path.dirname(dirty_path), exist_ok=True)
        text=''.join('\n'.join(b)+'\n\n' for b in kept)
        needs_newline=False
        if os.path.exists(dirty_path) and os.path.getsize(dirty_path)>0:
            with open(dirty_path,'rb') as rf:
                rf.seek(-1, os.SEEK_END)
                needs_newline = rf.read(1) != b'\n'
        with open(dirty_path, 'a') as tf:
            if needs_newline:
                tf.write('\n')
            tf.write(text)
    print(f"{name}: accepted_blocks={len(accepted)} staged={len(kept)} drop_train={dtrain} drop_self={dself} missing={len(missing)} stale={len(stale)}")
    return len(kept), missing

if __name__=='__main__':
    names=sys.argv[1:] or EXPERTS
    allm=[]
    for n in names:
        _,m=merge_for(n); allm.extend(m)
    if allm: print('MISSING_VERDICTS:', len(set(allm)))
