"""Small, re-encoded listing photos held for moderation."""
from io import BytesIO
import re
import secrets
import time

from flask import abort
from PIL import Image, ImageOps

PHOTO_UPLOAD_LIMIT = 4_000_000
PHOTO_SIZE_LIMIT = 160_000


def photo_tables(c):
    c.execute("""CREATE TABLE IF NOT EXISTS sale_photos (
        listing INTEGER PRIMARY KEY, token TEXT NOT NULL UNIQUE,
        image BLOB NOT NULL, status TEXT NOT NULL, updated REAL NOT NULL
    )""")
    c.execute('CREATE INDEX IF NOT EXISTS sale_photo_queue ON sale_photos(status,updated)')
    c.execute("""CREATE TABLE IF NOT EXISTS sale_terms_acceptance (
        listing INTEGER PRIMARY KEY, seller TEXT NOT NULL, version TEXT NOT NULL, accepted REAL NOT NULL
    )""")


def prepare_photo(file):
    if not file or not file.filename:
        return None
    data = file.stream.read(PHOTO_UPLOAD_LIMIT+1)
    if len(data)>PHOTO_UPLOAD_LIMIT:
        abort(413, 'Product photos must be 4 MB or smaller.')
    try:
        with Image.open(BytesIO(data),formats=['JPEG','PNG','WEBP']) as source:
            if source.width*source.height>12_000_000 or getattr(source,'is_animated',False):
                abort(400, 'Choose a still image up to 12 megapixels.')
            image=ImageOps.exif_transpose(source)
            image.thumbnail((1000,1000),Image.Resampling.LANCZOS)
            rgba=image.convert('RGBA')
            rgb=Image.new('RGB',rgba.size,'white')
            rgb.paste(rgba,mask=rgba.getchannel('A'))
            for quality in (82,65,48,32):
                result=BytesIO()
                rgb.save(result,'JPEG',quality=quality,optimize=True)
                if result.tell()<=PHOTO_SIZE_LIMIT:
                    return result.getvalue()
    except (OSError,ValueError,SyntaxError,Image.DecompressionBombError):
        abort(400, 'Choose a readable JPEG, PNG or WebP photo.')
    abort(400, 'This photo could not be resized. Choose a smaller image.')


def save_photo(c, listing, seller, data):
    pending=c.execute("""SELECT count(*) FROM sale_photos p JOIN sale_listings l ON l.id=p.listing
        WHERE l.seller=? AND p.listing!=? AND p.status='pending'""",(seller,listing)).fetchone()[0]
    if pending>=12:
        abort(429, 'You have 12 photos awaiting review. Wait for moderation before adding more.')
    total=c.execute('SELECT COALESCE(sum(length(image)),0) FROM sale_photos WHERE listing!=?',(listing,)).fetchone()[0]
    if total+len(data)>32_000_000:
        abort(409, 'Product photo storage is full.')
    c.execute('INSERT OR REPLACE INTO sale_photos VALUES (?,?,?,?,?)',
              (listing,secrets.token_hex(16),data,'pending',time.time()))


def is_photo_token(token):
    return bool(re.fullmatch(r'[0-9a-f]{32}',token))
