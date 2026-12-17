import json, collections, sys
from pathlib import Path
sys.path.insert(0,'src')
from rawlog import load_raw
raw,_=load_raw(Path('results/p2/raw_model_outputs.jsonl'))
d=[r for r in raw if r['arm']=='D']
print('D 组调用数:', len(d))
print('kb_ids 数量分布:', dict(collections.Counter(len(r.get('kb_ids') or []) for r in d)))
print('样例 kb_ids:', d[0].get('kb_ids'))
# 模型是否在理由中引用知识编号
import re
cite=sum(1 for r in d if re.search(r'K-[A-Z]+-\d+', r.get('raw_text') or ''))
print('D 组理由中显式引用知识编号的次数: %d/%d'%(cite, len(d)))
c=[r for r in raw if r['arm']=='C']
cite_c=sum(1 for r in c if re.search(r'K-[A-Z]+-\d+', r.get('raw_text') or ''))
print('C 组引用知识编号次数: %d/%d'%(cite_c, len(c)))
