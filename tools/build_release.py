"""Build a native process_package ZIP and normalized PF update manifest."""
import argparse
import hashlib
import json
import re
import zipfile
from pathlib import Path

from jsonschema import Draft202012Validator
from check_package import check, REPOSITORY, UPDATE_MANIFEST

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_ROOT_FILES = ('README.md', 'package.yaml', 'bundle.json', 'requirements.txt')
PUBLIC_DIRECTORIES = ('docs', 'examples', 'processes', 'prompts', 'schemas', 'tools', 'tests')
TEXT_SUFFIXES = {'.md', '.json', '.yaml', '.yml', '.py', '.txt'}


def release_manifest(bundle, archive, digest, previous, *, artifact_name=None):
    version = bundle['version']
    tag = 'v' + version
    subject_id = bundle['id']
    subjects = previous.get('subjects', [])
    prior = next((s for s in subjects if s['id'] == subject_id), {})
    entry = dict(version=version, channels=['stable'], stability='stable', prerelease=False,
        released_at=bundle['released_at'], yanked=False,
        source=dict(provider='github', repository=REPOSITORY, ref=tag),
        release=dict(changelog_url=f'https://raw.githubusercontent.com/{REPOSITORY}/{tag}/docs/CHANGELOG.md'),
        compatibility=dict(tested_processforge='1.3.0-alpha1', requires_contracts=['normalized-update-manifest-v1', 'process-package-zip']),
        dependencies=[dict(type='knowledge_package', id=d['id'], version=d['constraint']) for d in bundle['required_knowledge_packages']],
        artifacts=[dict(type='process_package', format='zip', url=f'https://github.com/{REPOSITORY}/releases/download/{tag}/{artifact_name or archive.name}', sha256=digest, size=archive.stat().st_size)],
        changes=[dict(breaking=False, summary='Joomla content management 1.0.0 with native PF update-site metadata and verified release payload.')],
        migration=dict(required=False))
    versions = [v for v in prior.get('versions', []) if v['version'] != version] + [entry]
    subject = dict(type='process_package', id=subject_id, name='Joomla Content Management', versions=versions)
    return dict(schema_version=1, product=dict(id=subject_id), generated_at=bundle['released_at'],
                channels=dict(stable=dict(latest=version)), subjects=[s for s in subjects if s['id'] != subject_id] + [subject])


def build(output, pf_schemas, private_check=None, *, validation_build=False, version=None):
    checked = check(pf_schemas)
    if checked['status'] != 'passed':
        raise ValueError('Package validation failed: ' + '; '.join(checked['failures']))
    bundle = json.loads((ROOT / 'bundle.json').read_text(encoding='utf-8'))
    if version is not None and version != bundle['version']:
        raise ValueError('Requested release version differs from bundle.json')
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
    digest = hashlib.sha256(staging.read_bytes()).hexdigest()
    feed_path = ROOT / UPDATE_MANIFEST
    previous = json.loads(feed_path.read_text(encoding='utf-8')) if feed_path.exists() else {}
    prior = next((v for s in previous.get('subjects', []) if s['id'] == bundle['id']
                  for v in s.get('versions', []) if v['version'] == bundle['version']), None)
    if prior and not validation_build and prior['artifacts'][0]['sha256'] != digest:
        staging.unlink()
        raise ValueError('Version artifact changed; bump version instead of replacing a published release')
    # The feed is external to the ZIP, avoiding a checksum/self-reference cycle.
    manifest = release_manifest(bundle, staging, digest, previous, artifact_name=target.name)
    schema = json.loads((pf_schemas / 'normalized-update-manifest.schema.json').read_text(encoding='utf-8-sig'))
    Draft202012Validator(schema).validate(manifest)
    staging.replace(target)
    serialized = json.dumps(manifest, ensure_ascii=False, indent=2) + '\n'
    (output / 'joomla-content-management.json').write_text(serialized, encoding='utf-8')
    if not validation_build:
        feed_path.parent.mkdir(parents=True, exist_ok=True)
        staged_feed = feed_path.with_suffix('.tmp')
        staged_feed.write_text(serialized, encoding='utf-8')
        staged_feed.replace(feed_path)
    (output / 'SHA256SUMS').write_text(digest + '  ' + target.name + '\n', encoding='utf-8')
    return dict(status='built', version=checked['version'], archive=target.name,
                sha256=digest, files=len(payloads), private_files_included=False,
                update_manifest='joomla-content-management.json', public_pointer_written=not validation_build,
                installed=False, published=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--pf-schemas', type=Path, required=True)
    parser.add_argument('--private-check', type=Path)
    parser.add_argument('--version', help='Assert that the requested version matches bundle.json')
    parser.add_argument('--validation-build', action='store_true', help='Build disposable artifacts without changing the public update pointer')
    args = parser.parse_args()
    print(json.dumps(build(args.output.resolve(), args.pf_schemas.resolve(), args.private_check,
                           validation_build=args.validation_build, version=args.version), indent=2))


if __name__ == '__main__':
    main()
