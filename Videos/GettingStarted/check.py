from pathlib import Path
from prompt2render import voicestudio_tts as vs
import json
d=Path(__file__).parent/'work'
for i in range(1,20):
 f=d/f'{i}.wav'
 if not f.exists(): continue
 j=f.with_suffix('.json')
 if not j.exists() or f.stat().st_mtime>j.stat().st_mtime:
  b,_=vs._post_form('/transcribe',{}, {'audio':(f.name,f.read_bytes())},timeout=120)
  j.write_bytes(b)
 print(i,json.loads(j.read_text())['text'],flush=True)
