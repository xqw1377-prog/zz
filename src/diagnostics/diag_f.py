import json, collections
from pathlib import Path
s=json.loads(Path('samples/p2/scenes.json').read_text(encoding='utf-8'))['scenes'][:60]
for x in s:
    if x['subject_kind']!='salient_proxy': continue
    c={k['id']:k for k in x['candidates']}
    print(x['scene_id'], 'base=',[round(v,3) for v in x['base_3x2_box']], 'F=',[round(v,3) for v in c['F']['box']], 'Fscale=',c['F']['scale'], 'A=',[round(v,3) for v in c['A']['box']])
