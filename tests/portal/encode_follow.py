"""Encode and decode-check the labels and media for a native follow-camera capture.

Requires Pillow and PyAV built with libx264. Run with --help for the input layout.
"""
import argparse
import json
import math
import os
import tempfile
from fractions import Fraction
from pathlib import Path

import av
from PIL import Image, ImageDraw, ImageFont


def face(size, bold=False):
    name = 'segoeuib.ttf' if bold else 'segoeui.ttf'
    names = [Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts' / name,
             'DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf']
    for font in names:
        try:
            return ImageFont.truetype(str(font), size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


def render(frame, source, size, count, font):
    w, h = size
    with Image.open(source) as raw:
        if raw.size != size:
            raise ValueError(f'{source} is {raw.size}, trajectory declares {size}')
        im = Image.new('RGB', (w, h + 84), '#101824')
        im.paste(raw.convert('RGB'), (0, 0))
    draw = ImageDraw.Draw(im)
    draw.line((0, h, w, h), fill='#697c90')
    at = frame['index']
    t = frame['t']
    draw.text((15, h + 6), 'FOLLOW CAMERA', font=font[0], fill='#f1f5f8')
    draw.text((w - 14, h + 7), f'{t:.2f} s   /   {at+1:02d} of {count}', anchor='ra',
              font=font[1], fill='#c0cdda')
    for x, field, label, color in [(15, 'shipSide', 'SHIP', '#ffc985'),
                                   (w // 2, 'cameraSide', 'CAMERA', '#84d9e0')]:
        side = frame[field]
        desc = {'A': 'Entrance A', 'B': 'Exit B'}[side]
        draw.rounded_rectangle((x, h + 43, x + 5, h + 63), radius=2, fill=color)
        draw.text((x+13, h+42), label, font=font[1], fill=color)
        draw.text((x+13+int(draw.textlength(label, font=font[1]))+10, h+40), desc,
                  font=font[2], fill='#ffffff')
    draw.rectangle((0, h + 80, w - 1, h + 83), fill='#263747')
    draw.rectangle((0, h + 80, round((w - 1)*(at+1)/count), h + 83), fill='#88c6d6')
    return im


def encode(capture):
    data = json.loads((capture/'trajectory.json').read_text(encoding='utf-8-sig'))
    frames = data['frames']
    w, h = int(data['width']), int(data['height'])
    fps = Fraction(str(data['fps']))
    count = len(frames)
    if not 0 < fps <= 120 or w < 400 or h < 2 or w % 2 or h % 2 or count < 2:
        raise ValueError('Expected a 400px-or-wider even-sized capture and 2+ frames at 0–120 fps')
    for i, f in enumerate(frames):
        if f['index'] != i or f['shipSide'] not in ('A', 'B') or f['cameraSide'] not in ('A', 'B'):
            raise ValueError(f'Invalid frame index or side at frame {i}')
        if not math.isfinite(f['t']) or abs((f['t']-frames[0]['t']) - float(i/fps)) > .002:
            raise ValueError(f'Trajectory timestamps disagree with its frame rate at {i}')
    paths = [capture/'frames'/f'frame-{f["index"]:04d}.png' for f in frames]
    if {p.name for p in paths} != {p.name for p in (capture/'frames').glob('frame-*.png')}:
        raise ValueError('The trajectory and numbered PNG sequence differ')
    fonts = (face(20, True), face(15, True), face(17))
    # Keep both endpoints in the small preview. GIF durations are integer centiseconds.
    stride = max(1, round(float(fps)/15))
    selected = sorted(set(range(0, count, stride)) | {count-1})
    ends = selected[1:] + [count]
    delays = [10*(round(float(b/fps)*100)-round(float(a/fps)*100)) for a,b in zip(selected,ends)]
    if min(delays) < 10:
        raise ValueError('GIF cannot represent the preview timing at this rate')
    picked = set(selected)
    previews = []
    with tempfile.TemporaryDirectory(prefix='encode-', dir=capture) as work:
        tmp = Path(work)
        mp4, gif = tmp/'portal-follow.mp4', tmp/'portal-follow.gif'
        with av.open(str(mp4), 'w', options={'movflags':'+faststart'}) as video:
            s = video.add_stream('libx264', rate=fps)
            s.width, s.height, s.pix_fmt = w, h + 84, 'yuv420p'
            s.options = {'preset':'medium','crf':'17'}
            for f, path in zip(frames, paths):
                canvas = render(f,path,(w,h),count,fonts)
                pic = av.VideoFrame.from_image(canvas)
                pic.pts, pic.time_base = f['index'], 1/fps
                for p in s.encode(pic):
                    video.mux(p)
                if f['index'] in picked:
                    pw = min(480, w)
                    previews.append(canvas.resize((pw,round(canvas.height*pw/w)),Image.Resampling.LANCZOS))
            for p in s.encode():
                video.mux(p)
        # A shared palette avoids flicker between frames. Sample every preview image.
        atlas = Image.new('RGB',(160,100*len(previews)))
        for i, frame in enumerate(previews):
            atlas.paste(frame.resize((160,100),Image.Resampling.BOX),(0,i*100))
        pal = atlas.quantize(256)
        quant = [im.quantize(palette=pal,dither=Image.Dither.NONE) for im in previews]
        quant[0].save(gif,save_all=True,append_images=quant[1:],duration=delays,loop=0,
                      optimize=False,disposal=1)
        with av.open(str(mp4)) as video:
            s = video.streams.video[0]
            rate, codec, fmt = s.average_rate, s.codec_context.name, s.codec_context.pix_fmt
            duration = s.duration*s.time_base
            times=[]
            for f in video.decode(s):
                if (f.width,f.height)!=(w,h+84):
                    raise ValueError('Encoded video size changed between frames')
                times.append(f.pts*f.time_base)
            if codec!='h264' or fmt!='yuv420p' or rate!=fps or times!=[i/fps for i in range(count)] or duration!=count/fps:
                raise ValueError(f'Unexpected decoded MP4 metadata {(codec,fmt,rate,len(times),duration)}')
        with Image.open(gif) as preview:
            if preview.n_frames!=len(selected) or preview.info.get('loop')!=0:
                raise ValueError('Unexpected preview frame count or loop setting')
            for i,expected in enumerate(delays):
                preview.seek(i)
                preview.load()
                if preview.info['duration']!=expected:
                    raise ValueError(f'Wrong GIF duration at frame {i}')
        report={'video':{'file':mp4.name,'codec':codec,'format':fmt,'dimensions':[w,h+84],
                         'fps':float(fps),'decodedFrames':count,'durationSeconds':float(duration),
                         'bytes':mp4.stat().st_size},
                'preview':{'file':gif.name,'dimensions':list(quant[0].size),'decodedFrames':len(selected),
                           'durationMs':sum(delays),'loop':'forever','bytes':gif.stat().st_size},
                'source':{'dimensions':[w,h],'lastSampleSeconds':frames[-1]['t'],
                          'labels':'Below the original scene image'}}
        for p in (mp4,gif):
            p.replace(capture/p.name)
        (capture/'encoded-media.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
        print(json.dumps(report,indent=2))


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture',type=Path,help='Folder with trajectory.json and frames/frame-0000.png onward')
    encode(parser.parse_args().capture.resolve())

