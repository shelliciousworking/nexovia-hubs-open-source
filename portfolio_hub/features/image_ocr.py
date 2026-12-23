"""Read visible image text locally for the credential check."""
from io import BytesIO
import os
import subprocess
from threading import BoundedSemaphore

from PIL import Image, ImageOps


class OCRUnavailable(Exception):
    """The configured scanner could not finish this request."""


_slots = BoundedSemaphore(2)
_runtime_variables = ('PATH', 'SystemRoot', 'TEMP', 'TMP', 'TESSDATA_PREFIX', 'LD_LIBRARY_PATH')


def image_text(stream, image_format):
    executable = os.getenv('NEXOVIA_OCR_BINARY', '').strip()
    if not executable:
        return ''
    if not _slots.acquire(blocking=False):
        raise OCRUnavailable()
    try:
        with Image.open(stream, formats=[image_format]) as source:
            # Scan a bounded copy of the first frame and leave the original intact.
            source.thumbnail((4096, 4096))
            oriented = ImageOps.exif_transpose(source)
            rgba = oriented.convert('RGBA')
            preview = Image.new('L', rgba.size, 255)
            preview.paste(rgba.convert('L'), mask=rgba.getchannel('A'))
            with BytesIO() as data:
                preview.save(data, format='PNG')
                environment = {name: os.environ[name] for name in _runtime_variables if name in os.environ}
                environment['OMP_THREAD_LIMIT'] = '1'
                result = subprocess.run(
                    [executable, 'stdin', 'stdout', '-l', 'eng', '--oem', '1', '--psm', '6'],
                    input=data.getvalue(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    env=environment, timeout=10, check=True,
                )
        return result.stdout.decode('utf-8', errors='replace')
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError, subprocess.SubprocessError):
        # Exception details can contain the recognized text.
        raise OCRUnavailable() from None
    finally:
        stream.seek(0)
        _slots.release()
