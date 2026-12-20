from pathlib import Path
from prompt2render import voicestudio_tts as vs
import time
out=Path(__file__).parent/'work'
vs.require_available()
p=vs.resolve_profile('Dr.Lone')
assert p['name'].lower()=='dr.lone',p['name']
print(p['name'],flush=True)
ref=vs.reference(p)
for i,line in enumerate((out.parent/'courseware.txt').read_text().splitlines(),20):
 f=out/f'{i}.wav'
 if f.exists():continue
 for attempt in range(3):
  try:
   f.write_bytes(vs._generate(line,ref,'en',1.0)); print(i,flush=True);break
  except Exception as e:
   print(str(e)[:150],flush=True);time.sleep(2)
