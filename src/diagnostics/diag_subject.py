import json, collections
from pathlib import Path
s=json.loads(Path('samples/p2/scenes.json').read_text(encoding='utf-8'))['scenes'][:60]
print('scene_type:', dict(collections.Counter(x['scene_type'] for x in s)))
print('subject_kind:', dict(collections.Counter(x['subject_kind'] for x in s)))
def area(b): return max(0.0,(b[2]-b[0]))*max(0.0,(b[3]-b[1]))
rows=[]
for x in s:
    sb=x['subject_box']; base=x['base_3x2_box']
    inter=area([max(sb[0],base[0]),max(sb[1],base[1]),min(sb[2],base[2]),min(sb[3],base[3])])
    a=area(sb)
    rows.append((x['scene_id'], x['subject_kind'], round(a,3), round(inter/a if a else 0,3), all(c['subject_cut'] for c in x['candidates'])))
print('subject_box 面积占比分布:', sorted(round(r[2],2) for r in rows))
deg=[r for r in rows if r[3]<0.999]
print('主体未被最大3:2取景完整包含的场景数: %d/%d'%(len(deg),len(rows)))
print('  其中 subject_kind:', dict(collections.Counter(r[1] for r in deg)))
allcut=[r for r in rows if r[4]]
print('六候选全部切断主体的场景数: %d/%d'%(len(allcut),len(rows)))
print('  其中 subject_kind:', dict(collections.Counter(r[1] for r in allcut)))
big=[r for r in rows if r[2]>=0.6]
print('subject_box 覆盖源图>=60%% 的场景数: %d'%len(big))
print('样例(前10):')
for r in rows[:10]: print(' ', r)
