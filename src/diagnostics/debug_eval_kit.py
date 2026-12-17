import json, sys
from pathlib import Path
sys.path.insert(0, 'src')
import eval_kit as K
items = K.build_items(n_scene=2)
kit = K.Kit(seed=20261217, variants=2)
res = K.run_with_stub(kit, items, K.StubPosition, K.WORK / 'debug')
for r in res[:12]:
    print(r['item_id'], r['kind'], 'variant', r['variant'], 'label=', r['choice_label'],
          'content=', r['choice_content'], 'slot=', r['slot'], 'correct=', r['correct_content'])
print('--- registry 样例 ---')
for k in list(kit.registry)[:4]:
    print(k, kit.registry[k])
