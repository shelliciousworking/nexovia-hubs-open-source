"""Test and publish the local Nexovia Hub sources.

Run with the project virtual environment. Railway deploys pushes to main.
"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = os.environ.get('NEXOVIA_PUBLISH_REPOSITORY','').strip()
ROOT_FILES = (
    'app.py', 'backup_crypto.py', 'backup_inventory.py', 'restore_backup.py',
    'setup_local.py', 'school_tests.py', 'security_tests.py', 'vault_tests.py', 'privacy_tests.py', 'requirements.txt',
    'CHANGELOG.md', 'README.md', 'TESTING.md', 'CONTRIBUTING.md', 'railway.json', 'railpack.json',
)
SOURCE_TYPES = {
    'ops': {'.py', '.html', '.sql', '.txt', '.ps1'},
    'portfolio_hub': {'.py'},
    'templates': {'.html'},
    'static': {'.js', '.css', '.png', '.svg', '.vtt', '.mp4', '.zip'},
}


def git(checkout, *args, capture=False, check=True):
    return subprocess.run(['git', *args], cwd=checkout, check=check, text=True,
                          capture_output=capture, env={**os.environ,'GIT_TERMINAL_PROMPT':'0'})


def source_paths():
    yield from (ROOT / name for name in ROOT_FILES)
    for folder, suffixes in SOURCE_TYPES.items():
        for path in (ROOT / folder).rglob('*'):
            if path.suffix in suffixes and path.is_file() and path.resolve().is_relative_to(ROOT):
                yield path


def publish(checkout, expected_base, message):
    git(checkout,'clone','--quiet','--depth','1','--branch','main',REPOSITORY,'.')
    base=git(checkout,'rev-parse','HEAD',capture=True).stdout.strip()
    if base != expected_base:
        raise SystemExit(f'Main is at {base}. Review and merge those changes before publishing this snapshot.')

    relative_paths=[]
    for source in source_paths():
        relative=source.relative_to(ROOT)
        destination=checkout / relative
        destination.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(source,destination)
        relative_paths.append(relative.as_posix())
    git(checkout,'add','--',*relative_paths)
    if git(checkout,'diff','--cached','--quiet',check=False).returncode == 0:
        print(f'No release changes to publish. Main is already at {base}.',flush=True)
        return

    git(checkout,'diff','--cached','--stat')
    subprocess.run([sys.executable,'-m','unittest','security_tests','school_tests'],
                   cwd=checkout,check=True)
    git(checkout,'-c','user.name='+os.environ.get('NEXOVIA_PUBLISH_GIT_NAME','Nexovia Release'),
        '-c','user.email='+os.environ.get('NEXOVIA_PUBLISH_GIT_EMAIL','nexovia-release@localhost'),
        'commit','--quiet','-m',message)
    commit=git(checkout,'rev-parse','HEAD',capture=True).stdout.strip()
    git(checkout,'push','origin','HEAD:main')
    print(f'Published {commit}. Check the corresponding Railway deployment.',flush=True)


def main():
    if not REPOSITORY:
        raise SystemExit('Set NEXOVIA_PUBLISH_REPOSITORY to the reviewed publication repository')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base',required=True,help='Reviewed full commit SHA currently on main')
    parser.add_argument('--message',required=True,help='Release commit message')
    args=parser.parse_args()
    with TemporaryDirectory(prefix='nexovia-publish-') as folder:
        publish(Path(folder),args.base,args.message)


if __name__ == '__main__':
    main()
