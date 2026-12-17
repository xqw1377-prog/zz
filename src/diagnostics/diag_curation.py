import json, collections
from pathlib import Path
c=json.loads(Path('samples/p2/curation.json').read_text(encoding='utf-8'))
keep=[x for x in c['items'] if x.get('decision')=='keep']
print('keep:', len(keep))
print('scene_type:', dict(collections.Counter(x.get('scene_type') for x in keep)))
print('license:', dict(collections.Counter(x.get('license') for x in keep)))
print('keys:', list(keep[0].keys()))
