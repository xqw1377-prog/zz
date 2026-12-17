import json
from pathlib import Path
s=json.loads(Path('samples/p2/scenes.json').read_text(encoding='utf-8'))
print('top keys:', list(s.keys()))
sc=s['scenes'][0]
print('scene keys:', list(sc.keys()))
print(json.dumps({k:v for k,v in sc.items() if k!='candidates'}, ensure_ascii=False, indent=1)[:1500])
print(json.dumps(sc['candidates'][0], ensure_ascii=False))
