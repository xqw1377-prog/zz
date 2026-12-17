import json, collections
from pathlib import Path
s=json.loads(Path('samples/p2/scenes.json').read_text(encoding='utf-8'))['scenes']
print('scenes:', len(s))
print('S001 source:', s[0]['source_file'])
print('subject_kind:', dict(collections.Counter(x['subject_kind'] for x in s)))
print('has_person:', dict(collections.Counter(x['has_person'] for x in s)))
print('scene_type:', dict(collections.Counter(x['scene_type'] for x in s)))
def area(b): return max(0.0,(b[2]-b[0]))*max(0.0,(b[3]-b[1]))
ratios=[area(x['subject_box']) for x in s if x['subject_box']]
print('subject_box 面积占比: min=%.3f mean=%.3f max=%.3f'%(min(ratios),sum(ratios)/len(ratios),max(ratios)))
print('面积占比>=0.9 的场景数:', sum(1 for r in ratios if r>=0.9))
dup=[x['scene_id'] for x in s if x['duplicate_candidates']]
print('存在候选几何重复的场景数: %d %s'%(len(dup), dup[:10]))
allcut=[x['scene_id'] for x in s if all(c['subject_cut'] for c in x['candidates'])]
print('六候选全部切断主体的场景数: %d/%d'%(len(allcut), len(s)))
print('  其中 subject_kind:', dict(collections.Counter(x['subject_kind'] for x in s if x['scene_id'] in set(allcut))))
feat=collections.defaultdict(list)
for x in s:
    for c in x['candidates']:
        feat[c['id']].append((c['subject_retained'], 1.0 if c['subject_cut'] else 0.0, c['edge_clearance']))
print('候选  retained  cut率  clearance')
for cid in sorted(feat):
    rows=feat[cid]
    print('  %s   %.4f  %.4f  %.4f'%(cid, sum(r[0] for r in rows)/len(rows), sum(r[1] for r in rows)/len(rows), sum(r[2] for r in rows)/len(rows)))
