import json, collections
from pathlib import Path
plans=[json.loads(l) for l in Path('results/p2/plans.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
raw=[json.loads(l) for l in Path('results/p2/raw_model_outputs.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
sel=collections.defaultdict(dict)
for p in plans: sel[p['scene_id']][p['created_by']['arm']]=p['framing']['selected_candidate_id']
full=[s for s,d in sel.items() if len(d)==5]
print('完整场景数:', len(full))
for arm in ('A','B','B2','C','D'):
    c=collections.Counter(sel[s][arm] for s in full)
    n=sum(c.values())
    print('%s A占比=%.1f%% %s'%(arm, 100*c['A']/n, dict(sorted(c.items()))))
print('C-D 一致率: %.3f'%(sum(1 for s in full if sel[s]['C']==sel[s]['D'])/len(full)))
print('C-B2 一致率: %.3f'%(sum(1 for s in full if sel[s]['C']==sel[s]['B2'])/len(full)))
for arm in ('C','D'):
    w=[r['wall_s'] for r in raw if r['arm']==arm]
    print(arm, 'n=%d mean=%.1f max=%.1f total=%.0fs'%(len(w), sum(w)/len(w), max(w), sum(w)))
print('own_box 非空:', sum(1 for r in raw if r.get('parsed') and r['parsed'].get('own_box')))
rel=collections.Counter(str(r['parsed'].get('subject_relation')) for r in raw if r.get('parsed'))
print('subject_relation:', dict(rel))
