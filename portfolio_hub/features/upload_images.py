"""Rebuild accepted raster files from decoded pixels, without input metadata."""
from tempfile import SpooledTemporaryFile
from PIL import Image, ImageOps

FORMATS={'.jpg':'JPEG','.jpeg':'JPEG','.png':'PNG','.webp':'WEBP','.gif':'GIF'}


def clean_image(stream, ext):
    target=SpooledTemporaryFile(max_size=4*1024*1024, mode='w+b')
    fmt=FORMATS[ext]
    try:
        stream.seek(0)
        with Image.open(stream,formats=[fmt]) as source:
            if source.width*source.height>40_000_000:
                raise ValueError('Image too large')
            frames=[]
            durations=[]
            pixels=0
            loop=source.info.get('loop')
            for index in range(301):
                try:
                    source.seek(index)
                except EOFError:
                    break
                pixels+=source.width*source.height
                if index>=300 or pixels>40_000_000:
                    raise ValueError('Animation too large')
                oriented=ImageOps.exif_transpose(source)
                mode='RGB' if fmt=='JPEG' or (source.mode=='RGB' and 'transparency' not in source.info) else 'RGBA'
                image=oriented.convert(mode)
                image.info.clear()
                frames.append(image)
                durations.append(max(0,min(65535,int(source.info.get('duration',100)))))
            options={}
            if fmt in ('JPEG','WEBP'):
                options['quality']=95
            if len(frames)>1:
                options.update(save_all=True,append_images=frames[1:],duration=durations)
                if loop is not None:options['loop']=max(0,min(65535,int(loop)))
                if fmt=='GIF':options['disposal']=2
            frames[0].save(target,fmt,**options)
        target.seek(0)
        return target
    except Exception:
        target.close()
        raise
