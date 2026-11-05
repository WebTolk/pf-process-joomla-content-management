"""Build a reproducible source candidate ZIP from an explicit public file list."""
import argparse
import hashlib
import json
import re
import zipfile
from pathlib import Path

from check_package import check

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_ROOT_FILES = ('README.md', 'package.yaml', 'bundle.json', 'requirements.txt')
PUBLIC_DIRECTORIES = ('docs', 'examples', 'processes', 'prompts', 'schemas', 'tools', 'tests')
TEXT_SUFFIXES = {'.md', '.json', '.yaml', '.yml', '.py', '.txt'}


def build(output, pf_schemas, private_check=None):
    checked = check(pf_schemas)
    if checked['status'] != 'passed':
        raise ValueError('Package validation failed: ' + '; '.join(checked['failures']))
    files = [ROOT / name for name in PUBLIC_ROOT_FILES]
    for name in ('LICENSE', 'NOTICE.md'):
        if (ROOT / name).is_file():
            files.append(ROOT / name)
    for name in PUBLIC_DIRECTORIES:
        files.extend(path for path in (ROOT / name).rglob('*')
                     if path.is_file() and path.suffix in TEXT_SUFFIXES and '__pycache__' not in path.parts)
    files = sorted(set(files))
    secrets = []
    if private_check:
        private = json.loads(private_check.read_text(encoding='utf-8'))
        secrets = [private[key].encode() for key in ('password', 'api_token') if private.get(key)]
    payloads = []
    for path in files:
        relative = path.relative_to(ROOT).as_posix()
        if path.is_symlink() or not path.resolve().is_relative_to(ROOT):
            raise ValueError('Release path escapes source: ' + relative)
        if any(re.search(r'(^\.|credential|private|secret)', part, re.I) for part in path.relative_to(ROOT).parts):
            raise ValueError('Private file in public release list: ' + relative)
        content = path.read_bytes().replace(b'\r\n', b'\n')
        if any(secret in content for secret in secrets):
            raise ValueError('Local credential detected in ' + relative)
        payloads.append((relative, content))
    manifest = ''.join(hashlib.sha256(data).hexdigest() + '  ' + name + '\n' for name, data in payloads).encode()
    payloads.append(('FILES.sha256', manifest))
    output.mkdir(parents=True, exist_ok=True)
    target = output / ('pf-joomla-content-management-' + checked['version'] + '.zip')
    staging = target.with_suffix('.tmp')
    with zipfile.ZipFile(staging, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in payloads:
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    with zipfile.ZipFile(staging) as archive:
        if archive.testzip() is not None or set(archive.namelist()) != {name for name, _ in payloads}:
            raise ValueError('ZIP integrity or content list mismatch')
    staging.replace(target)
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    (output / 'SHA256SUMS').write_text(digest + '  ' + target.name + '\n', encoding='utf-8')
    return dict(status='built', version=checked['version'], archive=target.name,
                sha256=digest, files=len(payloads), private_files_included=False,
                source_candidate=True, installed=False, published=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--pf-schemas', type=Path, required=True)
    parser.add_argument('--private-check', type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.output.resolve(), args.pf_schemas.resolve(), args.private_check), indent=2))


if __name__ == '__main__':
    main()
