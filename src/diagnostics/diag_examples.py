import json, sys
from pathlib import Path
sys.path.insert(0,'src')
from rawlog import load_raw
raw,_=load_raw(Path('results/p2/raw_model_outputs.jsonl'))
by={(r['scene_id'],r['arm']):r for r in raw}
scenes={s['scene_id']:s for s in json.loads(Path('samples/p2/scenes.json').read_text(encoding='utf-8'))['scenes']}
d=json.loads(Path('results/p2/failure_cases.json').read_text(encoding='utf-8'))
def show(sid, arm):
    r=by[(sid,arm)]; p=r.get('parsed') or {}
    print('=== %s-%s ==='%(sid,arm))
    print('场景:', scenes[sid]['title'], '| 类型:', scenes[sid]['scene_type'], '| 检出人物:', scenes[sid].get('has_person'), '| 主体框:', scenes[sid]['subject_box'])
    print('模型选择:', p.get('selected_candidate'), '| 主体:', p.get('primary_subject'), '| 关系:', p.get('subject_relation'))
    print('主体框:', p.get('subject_box'), '| 光线:', p.get('light_direction'), p.get('light_time'), '| 置信:', p.get('confidence'))
    print('why:', str(p.get('why'))[:220])
    print('actions:', p.get('actions'))
    print('unknowns:', p.get('unknowns'))
show('S019','D')
for x in d['failures']['subject_localization']:
    if x['type']=='subject-box-degenerate':
        show(x['scene_id'], x['arm']); break
for x in d['failures']['subject_localization']:
    if x['type']=='person-box-mismatch':
        show(x['scene_id'], x['arm']); print('检测框:', x['detail']['detector_box'], 'IoU:', x['detail']['iou']); break
