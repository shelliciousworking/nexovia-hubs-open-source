"""Host gate, pre-encryption and authenticated storage. No application-key fallback."""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from werkzeug.wrappers import Response

KEYS = ('NEXOVIA_VAULT_KEY', 'NEXOVIA_VAULT_VALIDATION', 'NEXOVIA_VAULT_CHECK')
LIMIT = 256 * 1024
INTERVALS = (5, 15, 30, 60)


class Rejected(ValueError):
    """Deliberately carries no secret, record or parser details."""


def encode(value):
    return json.dumps(value, separators=(',', ':'), sort_keys=True, allow_nan=False).encode()


def wipe(buffer):
    buffer[:] = b'\0' * len(buffer)


def configuration():
    """Only for explicit creation of an isolated development or test environment."""
    first, second = secrets.token_hex(32), secrets.token_hex(32)
    return dict(zip(KEYS, (first, second, hashlib.sha256((first+':'+second).encode()).hexdigest())))


def same(left, right):
    return isinstance(left, str) and isinstance(right, str) and hmac.compare_digest(left.encode(), right.encode())


class Host:
    def __init__(self, source):
        first, second, check = (source.get(k, '') for k in KEYS)
        if (not all(isinstance(s, str) and re.fullmatch('[a-f0-9]{64}', s) for s in (first, second, check))
                or same(first, second) or not same(check, hashlib.sha256((first+':'+second).encode()).hexdigest())):
            raise RuntimeError('Confidential storage unavailable')
        self._root = bytes.fromhex(first)
        self._auth = bytes.fromhex(second)
        self._check = check

    def live(self):
        # Compare with the validated startup values. No parsing or key derivation per request.
        return (same(self._root.hex(), os.environ.get(KEYS[0]))
                and same(self._auth.hex(), os.environ.get(KEYS[1]))
                and same(self._check, os.environ.get(KEYS[2])))

    def guard(self, app):
        def guarded(environ, start_response):
            if not self.live():
                return Response('Service unavailable', status=503, headers={'Cache-Control': 'no-store'})(environ, start_response)
            return app(environ, start_response)
        return guarded

    def tag(self, *parts):
        return hmac.digest(self._auth, encode(parts), 'sha256').hex()

    def pin(self, c):
        # The DB holds a key confirmation tag, never the keys or their recovery file.
        expected = self.tag('host-v1', self._check)
        row = c.execute("SELECT value FROM state WHERE name='vault:anchor'").fetchone()
        if row and same(row[0], expected):
            return
        if row or c.execute("SELECT 1 FROM state WHERE name LIKE 'vault:%' LIMIT 1").fetchone():
            raise RuntimeError('Confidential storage unavailable')
        c.execute('INSERT INTO state VALUES (?,?)', ('vault:anchor', expected))

    def backup_key(self, passkey):
        return hmac.digest(self._auth, b'backup-v3' + hmac.digest(self._root, passkey, 'sha256'), 'sha256')

    def _wrapping(self, epoch):
        salt = hmac.digest(self._auth, b'nexovia-vault-v1', 'sha256')
        return AESGCM(HKDF(algorithm=hashes.SHA256(), length=32, salt=salt,
                           info=encode(['wrapping', epoch])).derive(self._root))

    def seal(self, name, data, minutes=15):
        if not isinstance(data, bytearray) or not 0 < len(data) <= LIMIT or minutes not in INTERVALS:
            raise Rejected()
        key = bytearray(os.urandom(32))
        try:
            epoch = int(time.time()) // (minutes * 60) * (minutes * 60)
            context = encode(['v1', name, epoch])
            iv, nonce = os.urandom(12), os.urandom(12)
            try:
                payload = AESGCM(bytes(key)).encrypt(nonce, bytes(data), context)
            finally:
                wipe(data)
            wrapped = self._wrapping(epoch).encrypt(iv, bytes(key), context)
            block = base64.b64encode(iv + wrapped + nonce + payload).decode('ascii')
            return encode([1, epoch, block, self.tag('record', name, epoch, block)]).decode()
        finally:
            wipe(key)

    def verify(self, name, sealed):
        try:
            if not isinstance(sealed, str) or len(sealed) > LIMIT*2:
                raise Rejected()
            packet = json.loads(sealed)
            if not isinstance(packet, list) or len(packet) != 4:
                raise Rejected()
            version, epoch, block, signature = packet
            if (type(version) is not int or version != 1 or type(epoch) is not int or epoch < 0
                    or not isinstance(block, str) or not same(signature, self.tag('record', name, epoch, block))):
                raise Rejected()
            raw = base64.b64decode(block, validate=True)
            if not 88 < len(raw) <= 88 + LIMIT:
                raise Rejected()
            return epoch, raw
        except (ValueError, TypeError, RecursionError):
            raise Rejected() from None

    def open(self, name, sealed):
        epoch, raw = self.verify(name, sealed)
        context = encode(['v1', name, epoch])
        key = bytearray(self._wrapping(epoch).decrypt(raw[:12], raw[12:60], context))
        try:
            return bytearray(AESGCM(bytes(key)).decrypt(raw[60:72], raw[72:], context))
        finally:
            wipe(key)
