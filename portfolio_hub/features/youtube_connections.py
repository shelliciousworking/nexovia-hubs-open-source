"""Account-scoped YouTube consent and encrypted Google refresh credentials."""
import base64
import hashlib
import hmac
import json
import secrets

from cryptography.fernet import Fernet, InvalidToken


def connection_table(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS youtube_connections (
        kid TEXT PRIMARY KEY, version TEXT NOT NULL, generation TEXT NOT NULL, credential BLOB
    )''')


def read_connection(connection, account):
    connection_table(connection)
    return connection.execute(
        'SELECT version,generation,credential FROM youtube_connections WHERE kid=?', (account,)
    ).fetchone()


def record_consent(connection, account, version):
    connection_table(connection)
    connection.execute('''INSERT INTO youtube_connections (kid,version,generation) VALUES (?,?,?)
        ON CONFLICT(kid) DO UPDATE SET version=excluded.version,
        generation=CASE WHEN youtube_connections.version=excluded.version THEN youtube_connections.generation ELSE excluded.generation END''',
        (account, version, secrets.token_urlsafe(24)))


def remove_connection(connection, account):
    connection_table(connection)
    return connection.execute(
        'DELETE FROM youtube_connections WHERE kid=? RETURNING credential', (account,)
    ).fetchone()


def save_credential(connection, account, generation, previous, credential):
    return connection.execute(
        'UPDATE youtube_connections SET credential=? WHERE kid=? AND generation=? AND credential IS ?',
        (credential, account, generation, previous)
    ).rowcount == 1


class CredentialCipher:
    def __init__(self, secret):
        key = hmac.new(secret.encode(), b'portfolio-hub/youtube-refresh/v1', hashlib.sha256).digest()
        self.cipher = Fernet(base64.urlsafe_b64encode(key))

    def seal(self, account, client, token):
        return self.cipher.encrypt(json.dumps([account, client, token]).encode())

    def open(self, account, credential, client=None):
        if credential is None:
            return None
        try:
            stored_account, stored_client, token = json.loads(self.cipher.decrypt(credential))
        except (InvalidToken, ValueError, TypeError):
            return None
        if stored_account == account and (client is None or client == stored_client):
            return token
        return None
