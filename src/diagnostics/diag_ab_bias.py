import json, collections
from pathlib import Path
plans=[json.loads(l) for l in Path('results/p2_ab/plans.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
sel=collections.defaultdict(dict)
for p in plans: sel[p['scene_id']][p['created_by']['arm']]=p['framing']['selected_candidate_id']
for arm in ('A','B','B2'):
    c=collections.Counter(v[arm] for v in sel.values() if arm in v)
    n=sum(c.values())
    print(arm, 'n=%d'%n, dict(sorted(c.items())), 'A占比=%.1f%%'%(100*c['A']/n))
src=collections.Counter()
for l in Path('results/p2_ab/assembly_log.jsonl').read_text(encoding='utf-8').splitlines():
    if l.strip():
        r=json.loads(l)
        if r['arm']=='B2':
            for n in r['notes']:
                if n.startswith('rule_source='): src[n]+=1
print('B2 rule_source:', dict(src))
