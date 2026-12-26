"""Deterministic anatomy diagrams. Reuse settled artwork between narration events."""
import math
import os
import subprocess
from functools import lru_cache
from itertools import islice

from PIL import Image, ImageColor, ImageDraw, ImageFont

INK = '#f0f7ff'
SOFT = '#aac1d4'
MINT = '#69e5cd'
BG = '#0b192c'
COLORS = ['#58cfed', '#ffb768', '#73ddbc', '#b1a0ff', '#fe91a2']
PROFILES = {'fast': (854, 480, 15), 'balanced': (1280, 720, 30), 'quality': (1920, 1080, 30)}


@lru_cache(None)
def font(size, bold=False):
    custom = os.getenv('P2R_DIAGRAM_FONT')
    face = 'Bold' if bold else 'Regular'
    choices = [custom] if custom else [
        f'/System/Library/Fonts/Supplemental/Arial{" Bold" if bold else ""}.ttf',
        'arialbd.ttf' if bold else 'arial.ttf', f'LiberationSans-{face}.ttf',
        f'DejaVuSans{"-Bold" if bold else ""}.ttf']
    for name in choices:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    if custom:
        raise ValueError('Cannot read P2R_DIAGRAM_FONT')
    return ImageFont.load_default(size)


def label(draw, box, text, size, color=INK, bold=False, lines=1, minimum=18):
    """Fit measured glyph bounds. Ask for shorter copy instead of cropping."""
    x, y, w, h = box
    if not isinstance(text, str) or not text.strip() or len(text) > 240:
        raise ValueError('Use a short, nonempty diagram label')
    for pt in range(size, minimum - 1, -1):
        f = font(pt * 2, bold)
        rows = ['']
        for word in text.split():
            new = (rows[-1] + ' ' + word).strip()
            if rows[-1] and f.getlength(new) > w * 2:
                rows.append(word)
            else:
                rows[-1] = new
        if len(rows) > lines:
            continue
        value = '\n'.join(rows)
        a, b, c, d = draw.multiline_textbbox((0, 0), value, font=f, spacing=12)
        if c - a <= w * 2 and d - b <= h * 2:
            # Check final glyph bounds including descenders, not character counts.
            bounds = (x, y, x+(c-a)/2, y+(d-b)/2)
            if x < 64 or y < 36 or bounds[2] > 1216 or bounds[3] > 612:
                raise ValueError(f'Outside title-safe area: {text}')
            if not hasattr(draw, 'labels'):
                draw.labels = []
            for left, top, right, bottom in draw.labels:
                if x < right+2 and bounds[2]+2 > left and y < bottom+2 and bounds[3]+2 > top:
                    raise ValueError(f'Overlapping labels: {text}')
            draw.labels.append(bounds)
            draw.multiline_text((x*2-a, y*2-b), value, color, font=f, spacing=12)
            return
    raise ValueError(f'Shorten or split this label: {text}')


def tone(color, factor):
    return tuple(round(c*factor) for c in (ImageColor.getrgb(color) if isinstance(color, str) else color))


def poly(draw, points, fill):
    draw.polygon([(round(2*x), round(2*y)) for x, y in points], fill)


def slab(draw, x, y, w, depth, height, color):
    """Parallel projection with separate top, front and side materials."""
    a, b = (x-w, y), (x, y-depth)
    c, d = (x+w, y), (x, y+depth)
    low = lambda p: (p[0], p[1]+height)
    poly(draw, [a, d, low(d), low(a)], tone(color, .72))
    poly(draw, [d, c, low(c), low(d)], tone(color, .47))
    poly(draw, [a, b, c, d], color)
    draw.line([(px*2, py*2) for px, py in (a, d, c)], '#d8f4ff', 2)


def rect(draw, x, y, w, h, color, radius=10):
    draw.rounded_rectangle((2*x, 2*y, 2*(x+w), 2*(y+h)), radius*2, fill=color)


def track(draw, points, color):
    draw.line([(x*2, y*2) for x, y in points], color, 6, joint='curve')


def artwork(board, cue, number, resolution, phase=1.0):
    """Logical 1280x720 stage. Keep bottom 15% clear for captions."""
    im = Image.new('RGB', (2560, 1440), BG)
    draw = ImageDraw.Draw(im)
    parts, kind = board['parts'], board['kind']
    previous = board['cues'][number-1] if number else cue
    selected = cue['part'] - 1
    n = len(parts)
    palette = ['#ff6376', '#5fe69b', '#6da4ff'] if kind == 'light' else COLORS
    color = palette[selected]
    pins = []
    note = cue['note']
    label(draw, (72, 48, 865, 62), board['title'], 46, bold=True, minimum=32)
    label(draw, (1030, 65, 182, 29), f'{number+1:02}   /   {len(board["cues"]):02}', 22, SOFT, True)
    rect(draw, 72, 135, 704, 456, '#11263e', 26)
    for y in range(164, 580, 24):
        for x in range(99, 753, 24):
            draw.ellipse((2*x, 2*y, 2*x+3, 2*y+3), fill='#34506a')
    if kind == 'layers':
        step = min(130, 300/(n-1))
        if number == 0:
            step = 54 + (step-54)*phase
        centers = [362+(n-1)*step/2-i*step for i in range(n)]
        for x in [224, 624]:
            track(draw, [(x, centers[-1]), (x, centers[0])], '#47647e')
        for i, center in enumerate(centers):
            shade = COLORS[i] if i == selected else '#45627c'
            slab(draw, 424, center, 224, min(54, (step-22)/2), 18, shade)
            pins.append((164, center))
            track(draw, [(180, center), (213, center)], shade)
            # Only draw optical components for an explicitly labelled LCD stack.
            name = parts[i].casefold()
            if 'color filter' in name or 'colour filter' in name:
                for j in range(9):
                    slab(draw, 312+j*28, center, 14, 10, 4, ('#ff6376','#5fe69b','#6da4ff')[j%3])
            elif 'backlight' in name:
                for j in range(9):
                    rect(draw, 306+j*28, center-5, 12, 10, INK, 5)
            else:
                for j in range(-3, 4):
                    slab(draw, 424+j*42, center, 18, 9, 5, tone(shade, .76))
        path = [(424, centers[max(0, selected-1)]+35), (424, centers[selected]-30)]
    elif kind == 'flow':
        xs = [153+i*542/(n-1) for i in range(n)]
        track(draw, [(xs[0], 366), (xs[-1], 366)], '#7296aa')
        for i, x in enumerate(xs):
            shade = COLORS[i] if i == selected else '#45627c'
            pins.append((x, 451))
            slab(draw, x, 366, 58, 29, 20, shade)
            lift = phase*(i == selected) + (1-phase)*(number > 0 and i == previous['part']-1)
            top = 317-22*lift
            for offset in (-18, 18):
                track(draw, [(x+offset, top+40), (x+offset, 366)], SOFT)
            slab(draw, x, top, 40, 20, 38, shade)
            if i:
                mid = (xs[i-1]+x)/2
                poly(draw, [(mid-7, 356), (mid+8, 366), (mid-7, 376)], SOFT)
        path = [(xs[max(0, selected-1)], 254), (xs[selected], 254)]
        if selected == 0:
            path[0] = (111, 254)
    elif kind == 'light':
        rgb = [round(a+(b-a)*phase) for a,b in zip(previous['rgb'], cue['rgb'])]
        if rgb != cue['rgb']:
            note = 'Adjusting the light levels…'
        for i, shade in enumerate(palette):
            x = 177+i*87
            pins.append((x, 490))
            rect(draw, x-36, 238, 72, 212, '#091626', 17)
            level = round(188*rgb[i]/255)
            if level:
                rect(draw, x-24, 438-level, 48, level, shade, 11)
            label(draw, (x-21, 193, 52, 26), str(rgb[i]), 22, shade, True)
        track(draw, [(426, 351), (497, 351)], SOFT)
        poly(draw, [(490, 339), (510, 351), (490, 363)], SOFT)
        draw.ellipse((1064, 532, 1404, 872), fill=tuple(rgb), outline=INK, width=4)
        label(draw, (537, 467, 185, 32), '#%02X%02X%02X' % tuple(rgb), 25, INK, True)
        path = []
    else:
        pins = [(230, 365), (401, 288), (557, 365)]
        # Closed, single-loop circuit. Parts are source, switch and load in order.
        path = [(175, 330), (175, 245), (634, 245), (634, 480), (175, 480), (175, 397)]
        track(draw, path, '#8caabe')
        rect(draw, 151, 332, 48, 66, '#11263e')
        track(draw, [(175, 331), (175, 346)], '#8caabe')
        track(draw, [(175, 380), (175, 399)], '#8caabe')
        rect(draw, 141, 346, 68, 8, COLORS[0], 3)
        rect(draw, 157, 372, 36, 8, COLORS[0], 3)
        rect(draw, 350, 236, 100, 18, '#11263e')
        contact = previous['closed']*(1-phase) + cue['closed']*phase
        closed = contact == 1
        if closed != cue['closed']:
            note = 'Closing the switch…'
        angle = (1-contact)*math.pi/5
        track(draw, [(350, 245), (350+100*math.cos(angle), 245-100*math.sin(angle))], COLORS[1])
        for x in (350, 450):
            rect(draw, x-5, 240, 10, 10, INK, 5)
        if closed:
            for j in range(12):
                if j % 6 != 3:
                    a = j*math.pi/6
                    track(draw, [(634+r*math.cos(a), 365+r*math.sin(a)) for r in (53, 66)], COLORS[2])
        draw.ellipse((1188, 650, 1348, 810), fill=COLORS[2] if closed else '#233e56', outline=INK, width=6)
        for s in [-1, 1]:
            track(draw, [(611, 365-23*s), (657, 365+23*s)], BG if closed else SOFT)
        if not closed:
            path = []
        state = 'Closed · lamp on' if closed else 'Open · lamp off'
        label(draw, (252, 513, 385, 35), state, 24, INK, True)
    for i, (x, y) in enumerate(pins):
        rect(draw, x-18, y-18, 36, 36, palette[i], 18)
        label(draw, (x-6, y-8, 22, 20), str(i+1), 21, BG, True)
    # Persistent key preserves part identity across every cut.
    label(draw, (826, 165, 380, 30), cue.get('tag', 'FOLLOW THE CHANGE').upper(), 19, color, True)
    label(draw, (826, 210, 376, 118), note, 34, INK, True, 3, 25)
    for i, name in enumerate(parts):
        y = 346+i*48
        if selected == i:
            rect(draw, 812, y-8, 390, 42, '#213b53')
        rect(draw, 820, y-3, 30, 30, palette[i], 15)
        label(draw, (830, y+5, 19, 17), str(i+1), 18, BG, True)
        label(draw, (860, y, 328, 30), name, 24, INK if selected == i else SOFT, selected == i)
    for i in range(len(board['cues'])):
        stride = 1136/len(board['cues'])
        rect(draw, 72+i*stride, 605, stride-4, 4, MINT if i <= number else '#2b455f', 2)
    result = im.resize(resolution, Image.Resampling.LANCZOS)
    result.info['labels'] = draw.labels
    return result, path


def plan(board, sentences, frames, fps):
    if board['kind'] not in ('layers', 'flow', 'circuit', 'light'):
        raise ValueError('Choose layers, flow, light or circuit')
    n = len(board['parts'])
    if not 2 <= n <= 5 or (board['kind'] == 'circuit' and n != 3):
        raise ValueError('Use 2–5 parts, or exactly source, switch and load for a circuit')
    if not 1 <= len(board['cues']) <= 24:
        raise ValueError('Use 1–24 cues per section')
    if len(set(name.strip().casefold() for name in board['parts'])) != n:
        raise ValueError('Use distinct part labels')
    starts = []
    for cue in board['cues']:
        idx = cue['sentence']
        if type(idx) is not int or not 1 <= idx <= len(sentences):
            raise ValueError(f'Sentence {idx} is absent from alignment')
        if type(cue['part']) is not int or not 1 <= cue['part'] <= n:
            raise ValueError('Cue part must index a diagram label, starting at 1')
        if board['kind'] == 'light':
            rgb = cue.get('rgb')
            if n != 3 or not isinstance(rgb, list) or len(rgb) != 3 or any(type(x) is not int or not 0 <= x <= 255 for x in rgb):
                raise ValueError('Light diagrams need red, green, blue and three RGB bytes per cue')
        if board['kind'] == 'circuit' and type(cue.get('closed')) is not bool:
            raise ValueError('Every circuit cue needs a boolean closed state')
        # Reject explicit claims that contradict the circuit or channel state.
        import re
        note = cue['note'].casefold()
        if board['kind'] == 'circuit':
            wrong = r'\b(?:lamp|bulb) (?:is )?off\b|\bopen circuit\b' if cue['closed'] else r'\b(?:lamp|bulb) (?:is )?on\b|\bclosed circuit\b'
            if re.search(wrong, note):
                raise ValueError('Caption contradicts the circuit state')
        if board['kind'] == 'light':
            for channel, value in zip(('red','green','blue'),cue['rgb']):
                if re.search(r'\b'+channel+r' (?:is )?'+('off' if value else 'on')+r'\b',note):
                    raise ValueError('Caption contradicts RGB channel values')
        start = round(float(sentences[idx-1]['start'])*fps) if idx != 1 else 0
        if (not starts and idx != 1) or (starts and starts[-1] >= start) or start >= frames:
            raise ValueError('Begin at sentence 1 and advance in narration order')
        starts.append(start)
    return list(zip(starts, starts[1:]+[frames]))


def point(path, t):
    lengths = [math.dist(a, b) for a, b in zip(path, path[1:])]
    left = sum(lengths)*t
    for a, b, length in zip(path, path[1:], lengths):
        if left <= length:
            return tuple(x+(y-x)*left/length for x, y in zip(a, b))
        left -= length
    return path[-1]


def poses(board, spans, profile):
    w, h, fps = profile
    for i, (first, end) in enumerate(spans):
        cue = board['cues'][i]
        key = {'light':'rgb', 'circuit':'closed', 'flow':'part'}.get(board['kind'])
        changes = (i == 0 and board['kind'] in ('layers','flow')) or (
            i > 0 and key and cue[key] != board['cues'][i-1][key])
        settle = min(round(fps*.45), (end-first)//3) if changes else 0
        for frame in range(first, end):
            elapsed = frame-first
            if elapsed <= settle:
                u = elapsed/settle if settle else 1
                plate, path = artwork(board, cue, i, (w, h), u*u*(3-2*u))
            t = max(0, elapsed-settle)/max(1, end-first-settle-1)
            pos = point(path, t*t*(3-2*t)) if path and elapsed >= settle else None
            if pos:
                x, y = pos
                if any(l-16 < x < r+16 and t-16 < y < b+16 for l,t,r,b in plate.info['labels']):
                    raise ValueError(f'Motion hides a label in cue {i+1}')
            yield plate, pos, i


def raster(plate, pos):
    if not pos:
        return plate
    result = plate.copy()
    d = ImageDraw.Draw(result)
    x, y = pos
    scale = result.width/1280
    for r, c in [(14, '#163453'), (10, MINT), (5, '#ffffff')]:
        d.ellipse(tuple(round(v*scale) for v in (x-r, y-r, x+r, y+r)), fill=c)
    return result


def encode(path, source, profile, engine):
    w, h, fps = profile
    if engine == 'av':
        import av
        with av.open(str(path), 'w') as mux:
            stream = mux.add_stream('libx264', rate=fps)
            stream.width, stream.height, stream.pix_fmt = w, h, 'yuv420p'
            stream.options = {'preset':'veryfast', 'crf':'17'}
            for plate, pos, _ in source:
                frame = av.VideoFrame.from_image(raster(plate, pos))
                mux.mux(stream.encode(frame))
            mux.mux(stream.encode())
        return
    encoder = ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '17']
    if engine == 'videotoolbox':
        encoder = ['-c:v', 'h264_videotoolbox', '-b:v', '6M']
    with subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
                           '-s', f'{w}x{h}', '-r', str(fps), '-i', 'pipe:0', '-an',
                           *encoder, '-pix_fmt', 'yuv420p', str(path)], stdin=subprocess.PIPE) as proc:
        for plate, pos, _ in source:
            proc.stdin.write(raster(plate, pos).tobytes())
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError('Diagram encoding failed')


def render_project(project, script, preview=None, speed=None):
    """Render the aligned project. A preview never modifies accepted output."""
    import hashlib
    import json
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from PIL import __version__
    from . import align, cfg, finish, voice

    profile = PROFILES[speed or os.getenv('ACADENG_VIDEO_SPEED', 'balanced')]
    fps = profile[2]
    boards = json.loads((project / 'anatomy.json').read_text(encoding='utf8'))
    audio = voice.audio_map(project)
    cache = project / 'build' / 'diagrams'
    cache.mkdir(parents=True, exist_ok=True)
    clips = {}
    def digest(p):
        return hashlib.sha256(p.read_bytes()).hexdigest()
    fonts = [getattr(font(44, b), 'path', None) for b in (True, False)]
    renderer = [digest(Path(__file__)), __version__, profile,
                [digest(Path(p)) if p and Path(p).is_file() else str(p) for p in fonts]]
    for section in script.sections:
        if preview and section.index != preview:
            continue
        stem = section.stem
        board = boards[stem]
        timing = audio['sections'][stem]
        start = float(timing['start'])
        frames = round((start + float(timing['dur']))*fps) - round(start*fps)
        sentences = align.load(project, stem)['sentences']
        spans = plan(board, sentences, frames, fps)
        if preview:
            frames = min(frames, fps*5)
        key = hashlib.sha256(json.dumps([renderer, board, spans], sort_keys=True).encode()).hexdigest()
        dst = cache / ('preview.mp4' if preview else f'{stem}.mp4')
        stamp = dst.with_suffix('.json')
        if dst.exists() and stamp.exists() and stamp.read_text() == key + digest(dst):
            cfg.say(f'Reused verified diagram {stem}')
        else:
            cfg.say(f'Rendering diagram {stem} ({frames} frames)')
            with TemporaryDirectory(dir=cache) as tmp:
                path = Path(tmp) / 'clip.mp4'
                encode(path, islice(poses(board, spans, profile), frames), profile, 'pipe')
                result = subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0',
                    '-show_entries','stream=width,height,nb_frames','-of','json',str(path)])
                track = json.loads(result)['streams'][0]
                if (track['width'], track['height'], int(track['nb_frames'])) != (*profile[:2], frames):
                    raise ValueError(f'Incomplete diagram {stem}')
                path.replace(dst)
                stamp.write_text(key + digest(dst))
        clips[stem] = dst
    if preview:
        if not clips:
            raise ValueError('Unknown preview section')
        return next(iter(clips.values()))
    os.environ.update(P2R_WRITE_CAPTIONS='1', P2R_MUX_CAPTIONS='1')
    script.meta.update(outro='off', music='off', watermark='off')
    return finish.finish_manim(project, script, clips, burn=False, overlay='off')
