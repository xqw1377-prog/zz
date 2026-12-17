import json, collections
from pathlib import Path
p=Path('results/p2/plans.jsonl')
lines=[l for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]
bad=0
recs=[]
for l in lines:
    try: recs.append(json.loads(l))
    except Exception as e: bad+=1
print('lines=%d parsed=%d bad=%d'%(len(lines), len(recs), bad))
c=collections.Counter(r['created_by']['arm'] for r in recs)
print('per arm:', dict(c))
sids=sorted({r['scene_id'] for r in recs})
print('scenes touched:', len(sids), sids[-3:])
print('last record:', recs[-1]['plan_id'])
raw=Path('results/p2/raw_model_outputs.jsonl')
rl=[l for l in raw.read_text(encoding='utf-8').splitlines() if l.strip()]
print('raw lines=%d'%len(rl))
try:
    json.loads(rl[-1]); print('last raw ok')
except Exception as e: print('last raw BAD', e)
