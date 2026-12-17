import json, collections
from pathlib import Path
plans=[json.loads(l) for l in Path('results/p2/plans.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
have=collections.defaultdict(set)
for p in plans: have[p['scene_id']].add(p['created_by']['arm'])
missing=[(s,a) for s in sorted(have) for a in ('A','B','B2','C','D') if a not in have[s]]
print('plans=%d scenes=%d'%(len(plans), len(have)))
print('缺失组合:', missing)
