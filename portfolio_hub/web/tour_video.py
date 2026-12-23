"""Generate the visual release chapter from the same public notes as the update log."""
from functools import lru_cache
from io import BytesIO
from pathlib import Path
import subprocess
import os
from tempfile import TemporaryDirectory
from threading import Lock

from PIL import Image, ImageDraw, ImageFont
from imageio_ffmpeg import get_ffmpeg_exe

from .releases import public_releases


def media_environment():
    return {key:os.environ[key] for key in ('PATH','SystemRoot','TEMP','TMP','TMPDIR','LANG')
            if key in os.environ}

render_lock = Lock()


def release_cards(root):
    cards=[]
    for release in public_releases(root)[:2]:
        sections=release['sections']
        highlights=sections.get("What's new?") or sections.get('What changed?') or []
        cards.extend((release['version'],line) for line in highlights[:2])
    return tuple(cards)


def wrapped(draw,text,font,width):
    lines=[]
    line=''
    for word in text.split():
        trial=(line+' '+word).strip()
        if line and draw.textlength(trial,font=font)>width:
            lines.append(line)
            line=word
        else:line=trial
    if line:lines.append(line)
    return lines


def slide(version,body,dark):
    bg,ink,muted,rule=('#202025','#f5eee7','#d1c7c1','#4b4547') if dark else ('#f7f2eb','#29231e','#655b53','#d8cbbf')
    image=Image.new('RGB',(960,540),bg)
    draw=ImageDraw.Draw(image)
    for i,color in enumerate(('#c95f7a','#996bb6','#637ebd')):
        x=52+21*i
        draw.ellipse((x,54,x+15,69),fill=color)
    draw.text((124,43),'Nexovia Hub',fill=ink,font=ImageFont.load_default(size=31))
    draw.line((52,102,908,102),fill=rule,width=2)
    draw.text((52,134),version,fill=muted,font=ImageFont.load_default(size=23))
    for size in (43,39,35,31,27):
        font=ImageFont.load_default(size=size)
        lines=wrapped(draw,body,font,850)
        if len(lines)*(size+10)<300:break
    for i,line in enumerate(lines):
        draw.text((52,192+i*(size+10)),line,font=font,fill=ink)
    return image


@lru_cache(maxsize=2)
def _render(cards,dark):
    with TemporaryDirectory(prefix='nexovia-tour-') as tmp:
        folder=Path(tmp)
        for i,(version,body) in enumerate(cards):
            slide(version,body,dark).save(folder/f'{i}.png')
        target=folder/'updates.mp4'
        subprocess.run([get_ffmpeg_exe(),'-nostdin','-v','error','-framerate','1/12','-i',str(folder/'%d.png'),
            '-vf','fps=8,format=yuv420p','-c:v','libx264','-threads','1','-preset','veryfast','-movflags','+faststart',
            str(target)],check=True,timeout=45,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,env=media_environment())
        return target.read_bytes()


def release_video(cards,dark):
    with render_lock:
        return BytesIO(_render(cards,dark))

