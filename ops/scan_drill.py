"""One-off local ClamAV protocol drill with an inert, purpose-built test signature."""
import argparse
import hashlib
from io import BytesIO
from pathlib import Path
import socket
import subprocess
import tempfile
import time
from unittest.mock import patch

from werkzeug.datastructures import FileStorage
from werkzeug.exceptions import ServiceUnavailable, UnprocessableEntity
from portfolio_hub import upload_scan


def run(binary):
    marker = b'Nexovia harmless detection fixture for local testing only.'
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        # Never use the host's signature directory, daemon or network interfaces.
        (root/'fixture.hsb').write_text(f'{hashlib.sha256(marker).hexdigest()}:{len(marker)}:NexoviaFixture\n')
        with socket.socket() as reservation:
            reservation.bind(('127.0.0.1', 0))
            address = reservation.getsockname()
        conf = root/'clamd.conf'
        conf.write_text(f'Foreground yes\nDatabaseDirectory .\nTCPSocket {address[1]}\n'
                        'TCPAddr 127.0.0.1\nAlertExceedsMax yes\n')
        with subprocess.Popen([binary, '--config-file='+conf.name], cwd=root,
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) as daemon:
            try:
                with patch.object(upload_scan, 'enabled', return_value=True), \
                     patch.object(upload_scan, 'endpoint', return_value=address):
                    clean = FileStorage(BytesIO(b'normal synthetic document '*5000))
                    for _ in range(100):
                        if daemon.poll() is not None:
                            raise RuntimeError(daemon.stderr.read(700).decode(errors='replace'))
                        try:
                            upload_scan.scan_upload(clean, 200000)
                            break
                        except ServiceUnavailable:
                            time.sleep(.1)
                    else:
                        raise RuntimeError('No clean response from local scanner')
                    if clean.stream.tell() != 0:
                        raise RuntimeError('Spool did not rewind')
                    try:
                        upload_scan.scan_upload(FileStorage(BytesIO(marker)), 200000)
                    except UnprocessableEntity:
                        print('Local clamd passed: clean multi-chunk transfer, rewind, harmless signature blocked.')
                    else:
                        raise RuntimeError('The test signature was missed')
            finally:
                daemon.terminate()
                daemon.wait(timeout=10)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--clamd', type=Path, required=True)
    run(parser.parse_args().clamd.resolve(strict=True))
