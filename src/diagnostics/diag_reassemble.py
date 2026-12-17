import json, collections
from pathlib import Path
old={(p['scene_id'],p['created_by']['arm']):p for p in (json.loads(l) for l in Path('results/p2/plans_before_reassemble.jsonl').read_text(encoding='utf-8').splitlines() if l.strip())}
new={(p['scene_id'],p['created_by']['arm']):p for p in (json.loads(l) for l in Path('results/p2/plans.jsonl').read_text(encoding='utf-8').splitlines() if l.strip())}
print('old=%d new=%d keys一致=%s'%(len(old), len(new), set(old)==set(new)))
keys=collections.Counter(); selbad=0
for k in old:
    a,b=old[k],new[k]
    if a['framing']['selected_candidate_id']!=b['framing']['selected_candidate_id']: selbad+=1
    for f in set(a)|set(b):
        if a.get(f)!=b.get(f): keys[f]+=1
print('选择不一致数:', selbad)
print('变化字段:', dict(keys))
print('新 person.present=True:', sum(1 for p in new.values() if p['person']['present']))
print('旧 person.present=True:', sum(1 for p in old.values() if p['person']['present']))
print('新 execution.actions 非空:', sum(1 for p in new.values() if p['execution']['actions']))
