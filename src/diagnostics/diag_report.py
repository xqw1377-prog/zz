import json, collections, sys
from pathlib import Path
sys.path.insert(0, 'src')
from rawlog import load_raw
raw,_=load_raw(Path('results/p2/raw_model_outputs.jsonl'))
scenes={s['scene_id']: s for s in json.loads(Path('samples/p2/scenes.json').read_text(encoding='utf-8'))['scenes']}
ids={r['scene_id'] for r in raw}
print('60 场景中检测器检出人物的场景数:', sum(1 for s in ids if scenes[s].get('has_person')))
for arm in ('C','D'):
    rs=[r for r in raw if r['arm']==arm]
    ld=collections.Counter(str((r.get('parsed') or {}).get('light_direction')) for r in rs)
    rel=collections.Counter(str((r.get('parsed') or {}).get('subject_relation')) for r in rs)
    conf=[float((r.get('parsed') or {}).get('confidence') or 0) for r in rs]
    print(arm, 'light:', dict(ld))
    print(arm, 'relation:', dict(rel))
    print(arm, 'confidence min=%.2f mean=%.2f max=%.2f >=0.9比例=%.2f'%(min(conf), sum(conf)/len(conf), max(conf), sum(1 for c in conf if c>=0.9)/len(conf)))
    pc=[r for r in rs if str((r.get('parsed') or {}).get('subject_relation')) in ('person_primary','mutual_narrative')]
    withpos=sum(1 for r in pc if str((r.get('parsed') or {}).get('person_position') or '').strip() or str((r.get('parsed') or {}).get('person_pose') or '').strip())
    print(arm, '声称有人物=%d 其中给出站位或姿态=%d'%(len(pc), withpos))
    focal=[str((r.get('parsed') or {}).get('focal_length_mm')) for r in rs if (r.get('parsed') or {}).get('focal_length_mm') not in (None,'')]
    print(arm, '给出焦距=%d 值=%s'%(len(focal), sorted(set(focal))))
    # 声称有人物但检测器未检出
    bad=[r['scene_id'] for r in pc if not scenes[r['scene_id']].get('has_person')]
    print(arm, '声称有人物但检测器未检出:', bad)
    # 有人物但模型未声称
    miss=[r['scene_id'] for r in rs if scenes[r['scene_id']].get('has_person') and str((r.get('parsed') or {}).get('subject_relation'))=='landscape_primary']
    print(arm, '检出人物但模型判为 landscape_primary 的场景数:', len(miss))
