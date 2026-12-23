"""Extract a bounded PDF text layer locally. Keep only matching rule names."""
import json
import os
import subprocess
import tempfile
from threading import BoundedSemaphore
from . import public_language

slots=BoundedSemaphore(2)


def scan(stream,words):
    if not slots.acquire(blocking=False):return None
    try:
        stream.seek(0,2)
        if stream.tell()>32*1024*1024:return None
        stream.seek(0)
        with tempfile.TemporaryFile() as output:
            command=['prlimit','--as=536870912','--cpu=6','--fsize=2097152','--','pdftotext','-enc','UTF-8','-','-']
            subprocess.run(command,stdin=stream,stdout=output,stderr=subprocess.DEVNULL,
                           env={'PATH':os.defpath},timeout=8,check=True)
            output.seek(0)
            raw=output.read(2097153)
            pages=raw.decode('utf-8').rstrip('\n').removesuffix('\f').split('\f')
            if len(raw)>=2097152 or not all(page.strip() for page in pages):return None
            hits={}
            public_language.find(' '.join(pages),words,hits)
            return json.dumps({term:'PDF text: '+term for term in hits})
    except (OSError,ValueError,subprocess.SubprocessError):
        return None
    finally:
        stream.seek(0)
        slots.release()
