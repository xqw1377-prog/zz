import json, collections
from pathlib import Path
recs=[json.loads(l) for l in Path('results/p2/position_probe.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
print('已完成:', len(recs))
same=sum(1 for r in recs if r['same_candidate_as_original'])
print('与原 C 选择同一原始候选: %d/%d = %.1f%%'%(same, len(recs), 100*same/len(recs)))
letter=collections.Counter(r['selected_letter'] for r in recs)
print('打乱后选择的字母分布:', dict(sorted(letter.items())))
print('打乱后选择字母 A 的比例: %.1f%%'%(100*letter.get('A',0)/len(recs)))
orig_a=[r for r in recs if r['original_c_choice']=='A']
print('原 C 选 A 的场景数=%d，其中打乱后仍选同一候选=%d'%(len(orig_a), sum(1 for r in orig_a if r['same_candidate_as_original'])))
print('原 C 选 A 的场景中，打乱后仍选字母 A 的数量:', sum(1 for r in orig_a if r['selected_letter']=='A'))
# 打乱后字母 A 对应的原始候选
print('--- 明细 ---')
for r in recs:
    print('%s 顺序=%s 字母A对应=%s | 原C=%s | 打乱后字母=%s -> 候选=%s | %s'%(
        r['scene_id'], ''.join(r['letter_to_candidate'][k] for k in 'ABCDEF'),
        r['letter_to_candidate']['A'], r['original_c_choice'], r['selected_letter'],
        r['selected_candidate'], '一致' if r['same_candidate_as_original'] else '不一致'))
