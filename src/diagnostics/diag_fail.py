import json, collections
from pathlib import Path
d=json.loads(Path('results/p2/failure_cases.json').read_text(encoding='utf-8'))
for k in ('subject_hallucination','subject_localization','light_inconsistency'):
    f=d['failures'][k]
    print(k, len(f), dict(collections.Counter(x['type'] for x in f)))
print('---')
for x in d['failures']['subject_hallucination']: print(json.dumps(x, ensure_ascii=False))
print('--- light')
for x in d['failures']['light_inconsistency']: print(json.dumps(x, ensure_ascii=False))
