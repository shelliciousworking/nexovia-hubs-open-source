"""Lossless, authenticated database archives with legacy PHBACKUP1 recovery."""
import base64
import gzip
import hashlib
from io import BytesIO
import os
from tempfile import TemporaryFile

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

MAGIC=b'PHBACKUP1\n'
COMPRESSED_MAGIC=b'PHBACKUP2\n'
BOUND_MAGIC=b'PHBACKUP3\n'
LIMIT=64*1024*1024
MAX_ARCHIVE=2*LIMIT  # Legacy Fernet archives can exceed 64 MiB after base64.
MAX_EXPANDED=4*1024**3
CHUNK=1024*1024
SIGNATURES={b'S':b'SQLite format 3\x00', b'P':b'PGDMP'}
FORMATS={b'S':'sqlite',b'P':'postgres'}


class BackupLimit(ValueError):
    pass


def key_for(password,salt):
    if not isinstance(password,str) or not 16<=len(password)<=256:
        raise ValueError('Passphrase must contain 16–256 characters')
    return hashlib.scrypt(password.encode(),salt=salt,n=32768,r=8,p=1,maxmem=64*1024*1024,dklen=32)


def cipher(password,salt):
    return Fernet(base64.urlsafe_b64encode(key_for(password,salt)))


def copy_limited(source,target,limit):
    total=0
    while block:=source.read(CHUNK):
        total+=len(block)
        if total>limit:
            raise BackupLimit('Backup exceeds the permitted expanded size.')
        target.write(block)
    return total


class EncryptedWriter:
    def __init__(self,target,encryptor):
        self.target=target
        self.encryptor=encryptor

    def write(self,data):
        if self.target.tell()+len(data)+16>LIMIT:
            raise BackupLimit('This lossless backup could not fit within 64 MiB.')
        self.target.write(self.encryptor.update(data))
        return len(data)

    def flush(self):
        self.target.flush()


def archive_key(password,salt,magic):
    key=key_for(password,salt)
    if magic==BOUND_MAGIC:
        from portfolio_hub.vault_crypto import Host
        return Host(os.environ).backup_key(key)
    return key


def pack(source,target,password,kind='sqlite',*,bind_host=False):
    code=next((k for k,v in FORMATS.items() if v==kind),None)
    if code is None or source.read(len(SIGNATURES[code]))!=SIGNATURES[code]:
        raise ValueError('Database file does not match the selected engine.')
    source.seek(0)
    salt,nonce=os.urandom(16),os.urandom(12)
    magic=BOUND_MAGIC if bind_host else COMPRESSED_MAGIC
    header=magic+code+salt+nonce
    encryptor=Cipher(algorithms.AES(archive_key(password,salt,magic)),modes.GCM(nonce)).encryptor()
    encryptor.authenticate_additional_data(header)
    target.write(header)
    with gzip.GzipFile(fileobj=EncryptedWriter(target,encryptor),mode='wb',mtime=0,compresslevel=6) as compressed:
        copy_limited(source,compressed,MAX_EXPANDED)
    target.write(encryptor.finalize())
    target.write(encryptor.tag)
    return target.tell()


def unpack(source,target,password,expanded_limit=MAX_EXPANDED):
    source.seek(0,2)
    size=source.tell()
    source.seek(0)
    magic=source.read(len(MAGIC))
    if magic==MAGIC:
        if size>MAX_ARCHIVE:
            raise BackupLimit('Legacy backup exceeds its archive limit.')
        salt=source.read(16)
        raw=cipher(password,salt).decrypt(source.read())
        if len(raw)>min(LIMIT,expanded_limit):
            raise BackupLimit('Legacy backup exceeds the permitted expanded size.')
        if not raw.startswith(SIGNATURES[b'S']):
            raise ValueError('Invalid SQLite backup.')
        target.write(raw)
        return 'sqlite',len(raw)
    if magic not in (COMPRESSED_MAGIC,BOUND_MAGIC) or size>LIMIT:
        raise ValueError('Invalid backup format or size.')
    code,salt,nonce=source.read(1),source.read(16),source.read(12)
    header=magic+code+salt+nonce
    if code not in FORMATS or size<=len(header)+16:
        raise ValueError('Invalid backup header.')
    source.seek(-16,2)
    decryptor=Cipher(algorithms.AES(archive_key(password,salt,magic)),modes.GCM(nonce,source.read(16))).decryptor()
    decryptor.authenticate_additional_data(header)
    source.seek(len(header))
    remaining=size-len(header)-16
    with TemporaryFile() as compressed:
        while remaining:
            block=source.read(min(CHUNK,remaining))
            if not block:
                raise ValueError('Incomplete backup.')
            remaining-=len(block)
            compressed.write(decryptor.update(block))
        compressed.write(decryptor.finalize())
        compressed.seek(0)
        with gzip.GzipFile(fileobj=compressed,mode='rb') as decoded:
            prefix=decoded.read(len(SIGNATURES[code]))
            if prefix!=SIGNATURES[code]:
                raise ValueError('Unexpected database format.')
            target.write(prefix)
            total=len(prefix)+copy_limited(decoded,target,expanded_limit-len(prefix))
    return FORMATS[code],total


def encrypt(data,password):
    target=BytesIO()
    pack(BytesIO(data),target,password)
    return target.getvalue()


def decrypt(data,password):
    target=BytesIO()
    kind,_=unpack(BytesIO(data),target,password)
    if kind!='sqlite':
        raise ValueError('Expected a SQLite database.')
    return target.getvalue()
