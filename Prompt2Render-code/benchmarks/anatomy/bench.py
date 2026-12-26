"""Run from Prompt2Render-code with PYTHONPATH=. and NODE_PATH for browser.cjs."""
import json
import subprocess
import sys
import time
from pathlib import Path
from prompt2render import anatomy_fast as af

here = Path(__file__).parent
out = Path(sys.argv[1]).resolve()
out.mkdir(exist_ok=True, parents=True)
boards = list(json.loads((here/'anatomy.json').read_text()).values())
boards += [
    dict(title='Closing a circuit', kind='circuit', parts=['Battery','Switch','Lamp'],
         cues=[dict(sentence=i+1, part=i+1, closed=i>0, note=note)
               for i,note in enumerate(['The gap breaks the path.', 'Close the switch.', 'The bulb lights up.'])]),
    dict(title='Inside a processor', kind='flow', parts=['Fetch','Decode','Execute'],
         cues=[dict(sentence=i+1, part=i+1,note=note)
               for i,note in enumerate(['Read the instruction.', 'Identify the operation.', 'Perform the operation.'])])]
profile = af.PROFILES['balanced']


def frames():
    for k, board in enumerate(boards):
        n = len(board['cues'])
        spans = [(round(i*450/n), round((i+1)*450/n)) for i in range(n)]
        for plate, pos, i in af.poses(board, spans, profile):
            yield plate, pos, 10*k+i


def run(engine):
    t = time.perf_counter()
    dst = out/(engine+'.mp4')
    if engine == 'browser':
        rows = []
        last = None
        for plate, pos, _ in frames():
            if plate is not last:
                last = plate
                i = len(rows)
                plate.save(out/f'{i}.png', compress_level=1)
            rows.append([i,pos])
        (out/'frames.json').write_text(json.dumps(rows))
        subprocess.run(['node',str(here/'browser.cjs'),str(out)],check=True,timeout=180)
    else:
        af.encode(dst, frames(), profile, engine)
    elapsed = time.perf_counter()-t
    data = subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(dst)])
    track = json.loads(data)['streams'][0]
    assert (track['width'],track['height'],int(track['nb_frames']),track['codec_name']) == (1280,720,1800,'h264')
    print(engine, round(elapsed,3), dst.stat().st_size, flush=True)


for engine in sys.argv[2:]:
    run(engine)
