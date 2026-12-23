"""Local-only helper. The web service never imports this file."""
import base64
import hashlib
import hmac
import json
from pathlib import Path
import re
from cryptography.hazmat.primitives import serialization as ser
from cryptography.hazmat.primitives.asymmetric import mlkem, x25519
from cryptography.hazmat.primitives.hpke import (
    AEAD, KDF, KEM, MLKEM768X25519PrivateKey, MLKEM768X25519PublicKey, Suite,
)

SUITE = Suite(KEM.MLKEM768_X25519, KDF.HKDF_SHA256, AEAD.AES_256_GCM)
MAGIC = b'NEXOVIA-SEALED-1:'
MAX = 190 * 1024


def check(ok):
    if not ok:
        raise ValueError('Wrong file, workspace or key')


def b64(value):
    return base64.b64encode(value).decode('ascii')


def raw(value):
    return base64.b64decode(value, validate=True)


def output(path, data):
    with Path(path).open('xb') as f:
        f.write(data)


def read(path, limit=16384):
    with Path(path).open('rb') as f:
        data = f.read(limit + 1)
    check(0 < len(data) <= limit)
    return data


def keys(password):
    check(len(password) >= 16)
    pair = (mlkem.MLKEM768PrivateKey.generate(), x25519.X25519PrivateKey.generate())
    protection = ser.BestAvailableEncryption(password)
    secret = [b64(k.private_bytes(ser.Encoding.DER, ser.PrivateFormat.PKCS8, protection)) for k in pair]
    public = [b64(k.public_key().public_bytes_raw()) for k in pair]
    return (json.dumps(['NV-PRIVATE-1', *secret]).encode(),
            json.dumps(['NV-PUBLIC-1', *public]).encode())


def plain(data):
    check(0 < len(data) <= MAX and data.decode('utf8').strip()
          and not any(b < 32 and b not in (9, 10, 13) for b in data))
    check(not data.startswith((b'["NV-PRIVATE-', b'-----BEGIN ', MAGIC)))
    return data


def seal(public, workspace, data):
    marker, a, b = json.loads(public)
    check(marker == 'NV-PUBLIC-1' and re.fullmatch('[a-f0-9]{32}', workspace))
    recipient = MLKEM768X25519PublicKey(mlkem.MLKEM768PublicKey.from_public_bytes(raw(a)),
                                       x25519.X25519PublicKey.from_public_bytes(raw(b)))
    header = MAGIC + workspace.encode() + b':'
    packet = header + base64.b64encode(SUITE.encrypt(plain(data), recipient, header))
    return packet, hashlib.sha256(packet).hexdigest().encode()


def unseal(private, password, packet, receipt):
    check(hmac.compare_digest(hashlib.sha256(packet).hexdigest().encode(), receipt.strip()))
    marker, a, b = json.loads(private)
    check(marker == 'NV-PRIVATE-1')
    key = MLKEM768X25519PrivateKey(ser.load_der_private_key(raw(a), password),
                                  ser.load_der_private_key(raw(b), password))
    header = packet[:len(MAGIC)+33]
    check(re.fullmatch(MAGIC + b'[a-f0-9]{32}:', header))
    return plain(SUITE.decrypt(raw(packet[len(header):]), key, header))


def main():
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog, ttk
    root = tk.Tk()
    root.title('Nexovia Hub · Offline kluis')
    panel = ttk.Frame(root, padding=24)
    panel.pack(fill='both', expand=True)
    ttk.Label(panel, text='Offline kluis', font=('Segoe UI', 17, 'bold')).pack(anchor='w')
    ttk.Label(panel, text='Werk op een vertrouwde computer. Upload alleen het .nvx-bestand. '
              'Bewaar je sleutel, wachtzin en controlebewijs veilig buiten de website.',
              wraplength=430).pack(anchor='w', pady=12)

    class Cancel(Exception):
        pass

    def need(value):
        if not value:
            raise Cancel()
        return value

    def choose(label, extension):
        return need(filedialog.askopenfilename(title=label, filetypes=[(label, '*.' + extension)]))

    def destination(label, ext):
        return Path(need(filedialog.asksaveasfilename(title=label, defaultextension=ext,
                    confirmoverwrite=False, filetypes=[(label, '*' + ext)])))

    def password(prompt):
        return need(simpledialog.askstring('Wachtzin', prompt, show='*')).encode()

    def create():
        pw = password('Nieuwe unieke wachtzin van minstens 16 tekens')
        check(len(pw.decode()) >= 16 and pw == password('Herhaal je wachtzin'))
        private, public = keys(pw)
        path = destination('Nieuwe privésleutel', '.nvprivate')
        pub = path.with_suffix('.nvpublic')
        check(not pub.exists() and path.suffix == '.nvprivate')
        test, digest = seal(public, '0'*32, b'check')
        check(unseal(private, pw, test, digest) == b'check')
        output(path, private)
        output(pub, public)
        return 'Sleutelpaar getest en opgeslagen. Maak een offline reservekopie. Deel alleen .nvpublic via een vertrouwd kanaal.'

    def encrypt():
        public = read(choose('Vertrouwde publieke sleutel', 'nvpublic'))
        scope = need(simpledialog.askstring('Werkruimte', 'Plak de werkruimtecode uit de kluis')).strip()
        data = read(choose('UTF-8-tekst tot 190 KiB', 'txt'), MAX)
        packet, receipt = seal(public, scope, data)
        path = destination('Versleuteld bestand', '.nvx')
        check(path.suffix == '.nvx' and not path.exists())
        output(path.with_suffix('.nvreceipt'), receipt)
        output(path, packet)
        return 'Upload alleen .nvx. Bewaar .nvreceipt apart en deel het rechtstreeks met de ontvanger. Test herstel voordat je het origineel verwijdert.'

    def decrypt():
        packet = read(choose('Versleuteld bestand', 'nvx'), 256*1024)
        receipt = read(choose('Oorspronkelijk controlebewijs', 'nvreceipt'), 128)
        private = read(choose('Privésleutel', 'nvprivate'))
        data = unseal(private, password('Je lokale wachtzin'), packet, receipt)
        output(destination('Nieuwe leesbare kopie', '.txt'), data)
        return 'Gecontroleerd en geopend. De nieuwe tekstkopie is leesbaar. Bewaar die veilig.'

    def perform(action):
        try:
            messagebox.showinfo('Offline kluis', action())
        except Cancel:
            return
        except FileExistsError:
            messagebox.showerror('Bestand bestaat', 'Kies een nieuwe naam. Bestaande bestanden worden nooit overschreven.')
        except Exception:
            messagebox.showerror('Niet gelukt', 'Controleer je bestanden, wachtzin, werkruimtecode en schrijfrechten.')

    for label, fn in [('1   Sleutelpaar maken', create), ('2   Tekst versleutelen', encrypt),
                      ('3   Bestand controleren en openen', decrypt)]:
        ttk.Button(panel, text=label, command=lambda f=fn: perform(f), padding=9).pack(fill='x', pady=3)
    root.mainloop()


if __name__ == '__main__':
    main()
