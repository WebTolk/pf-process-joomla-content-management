"""Check native PF installation/update behavior in a new disposable workplace."""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path, PurePosixPath

import yaml


def archive_manifest(path):
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            name = info.filename
            if name.startswith(('/', '\\')) or '\\' in name or ':' in name or '..' in PurePosixPath(name).parts:
                raise ValueError('Unsafe archive entry')
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError('Archive symlinks are not accepted')
        return yaml.safe_load(archive.read('package.yaml'))


def tree_hashes(root):
    return {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in root.rglob('*') if path.is_file()}


def run_smoke(pf_cli, workspace, base_archive, update_archive):
    if workspace.exists():
        raise ValueError('Use a new nonexistent disposable workplace directory')
    base, update = archive_manifest(base_archive), archive_manifest(update_archive)
    if base['id'] != update['id'] or base['version'] == update['version']:
        raise ValueError('Supply different versions of the same package')
    if update.get('type') != 'process_package':
        raise ValueError('Update archive requires type: process_package')
    subject_id = update['id']
    channel = 'alpha' if '-alpha.' in update['version'] else 'dev' if '-dev.' in update['version'] else 'stable'
    logs = []

    def native(*arguments, allow_failure=False):
        result = subprocess.run([sys.executable, str(pf_cli), *map(str, arguments)], timeout=45,
                                capture_output=True, text=True, encoding='utf-8', errors='replace')
        failed = result.returncode != 0 or bool(re.search(r'(?m)^(?:FAIL|ERROR):', result.stdout))
        logs.append(dict(command=list(map(str, arguments)), exit_code=result.returncode,
                         diagnostic_failure=failed, stdout=result.stdout, stderr=result.stderr))
        if failed and not allow_failure:
            raise RuntimeError('Native PF check failed: ' + arguments[0])
        return result.stdout, failed

    report = dict(schema_version=1, subject_id=subject_id, base_version=base['version'],
                  update_version=update['version'], fixture_seed='preinstalled_fixture_not_native_fresh_install',
                  native_steps=[], checks={}, gaps=[])
    try:
        native('init-workplace', '--root', workspace, '--apply')
        manifest_path, changelog = workspace / 'local-update.json', workspace / 'local-changelog.md'
        changelog.write_text('Local native updater smoke fixture.\n', encoding='utf-8')
        manifest = dict(schema_version=1, product=dict(id=subject_id), generated_at='2026-11-05T00:00:00Z',
            subjects=[dict(type='process_package', id=subject_id, versions=[dict(
                version=update['version'], channels=[channel], stability=channel,
                prerelease=channel != 'stable', yanked=False, source=dict(provider='local-smoke'),
                artifacts=[dict(type='process_package', format='zip', url=update_archive.as_uri(),
                                sha256=hashlib.sha256(update_archive.read_bytes()).hexdigest())])])])
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding='utf-8')
        source = dict(id='jcm-local', enabled=True, manifest_url=manifest_path.as_uri(),
                      changelog_url=changelog.as_uri(), channel=channel, include_prereleases=True,
                      trust=dict(require_https=False, require_sha256=True),
                      policy=dict(auto_check=True, auto_stage=False, auto_apply=False))
        bootstrap_file = workspace / 'registries/update-sources.yaml'
        bootstrap = yaml.safe_load(bootstrap_file.read_text(encoding='utf-8'))
        bootstrap['sources'] = [dict(source, subjects=[dict(type='process_package', ids=[subject_id])])]
        bootstrap_file.write_text(yaml.safe_dump(bootstrap, sort_keys=False), encoding='utf-8')

        def refresh():
            native('update', 'entity-sources', 'rebuild', '--workplace', workspace)
            native('update', 'candidates', 'refresh', '--workplace', workspace, '--channel', channel)
            data = json.loads((workspace / 'runtime/update/candidates.json').read_text(encoding='utf-8'))
            return [item for item in data['candidates'] if item['subject']['id'] == subject_id
                    and item['available_version'] == update['version']]

        report['checks']['fresh_install_discovery'] = bool(refresh())
        if not report['checks']['fresh_install_discovery']:
            report['gaps'].append('fresh_install_not_discovered')
        installation = workspace / 'packages/joomla-content-management'
        installation.mkdir(parents=True)
        with zipfile.ZipFile(base_archive) as archive:
            for info in archive.infolist():
                target = (installation / info.filename).resolve()
                if not target.is_relative_to(installation) or (info.external_attr >> 16) & 0o170000 == 0o120000:
                    raise ValueError('Unsafe base archive entry')
            archive.extractall(installation)
        package_file = installation / 'package.yaml'
        installed = yaml.safe_load(package_file.read_text(encoding='utf-8'))
        installed.update(type='process_package', update_sites=[source])
        package_file.write_text(yaml.safe_dump(installed, sort_keys=False), encoding='utf-8')
        subjects_file = workspace / 'registries/installed-subjects.yaml'
        subjects_file.write_text(yaml.safe_dump(dict(schema_version=1, subjects=[dict(
            type='process_package', id=subject_id, scope='workplace', version=base['version'],
            install_path=str(installation), update_sites=[source])]), sort_keys=False), encoding='utf-8')
        local_rules = workspace / 'project-site-rules.md'
        local_rules.write_text('Operator Markdown outside the vendor package.\n', encoding='utf-8')
        rules_hash = hashlib.sha256(local_rules.read_bytes()).hexdigest()
        baseline = tree_hashes(installation)
        candidates = refresh()
        if len(candidates) != 1 or not candidates[0]['installable']:
            raise RuntimeError('Expected one exact installable native update candidate')
        candidate_id = candidates[0]['id']
        report['native_candidate_id'] = candidate_id
        for operation in ('stage', 'verify'):
            native('update', operation, '--workplace', workspace, '--candidate', candidate_id)
            report['native_steps'].append(operation)
        native('update', 'apply', '--workplace', workspace, '--candidate', candidate_id, '--confirm')
        report['native_steps'].append('apply')

        def registered_version():
            entries = yaml.safe_load(subjects_file.read_text(encoding='utf-8'))['subjects']
            exact = [item for item in entries if item['id'] == subject_id and item['type'] == 'process_package']
            if len(exact) != 1:
                raise RuntimeError('Ambiguous installed subject identity')
            return exact[0]['version']

        report['checks']['update_payload_version'] = yaml.safe_load(package_file.read_text(encoding='utf-8'))['version'] == update['version']
        report['checks']['update_registered_version'] = registered_version() == update['version']
        with zipfile.ZipFile(update_archive) as archive:
            report['checks']['update_payload_bytes'] = all(
                (installation / name).read_bytes() == archive.read(name)
                for name in archive.namelist() if not name.endswith('/'))
        report['checks']['project_rules_preserved_after_update'] = hashlib.sha256(local_rules.read_bytes()).hexdigest() == rules_hash
        listing, _ = native('pack-list', '--workplace', workspace, '--available')
        discoverable = any(line.split('\t')[0] == subject_id for line in listing.splitlines())
        _, activation_failed = native('pack-activate', '--id', subject_id, '--workplace', workspace, allow_failure=True)
        report['checks']['process_pack_activation_available'] = discoverable and not activation_failed
        if not report['checks']['process_pack_activation_available']:
            report['gaps'].append('process_pack_activation_unavailable')
        native('update', 'rollback', '--workplace', workspace, '--candidate', candidate_id)
        report['native_steps'].append('rollback')
        report['checks']['rollback_payload_bytes'] = tree_hashes(installation) == baseline
        report['checks']['rollback_registered_version'] = registered_version() == base['version']
        report['checks']['project_rules_preserved_after_rollback'] = hashlib.sha256(local_rules.read_bytes()).hexdigest() == rules_hash
        if not report['checks']['rollback_registered_version']:
            report['gaps'].append('rollback_registry_version_mismatch')
        report['checks']['active_work_capsule_semantics'] = 'not_tested'
        report['status'] = 'partial' if report['gaps'] or any(v is False for v in report['checks'].values()) else 'passed'
    finally:
        if workspace.exists():
            (workspace / 'jcm-native-step-log.json').write_text(json.dumps(logs, indent=2), encoding='utf-8')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('pf-cli', 'workspace', 'base-archive', 'update-archive', 'report'):
        parser.add_argument('--' + name, required=True, type=Path)
    args = parser.parse_args()
    report = run_smoke(args.pf_cli.resolve(), args.workspace.resolve(),
                       args.base_archive.resolve(), args.update_archive.resolve())
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, indent=2))
    return 0 if report['status'] == 'passed' else 2


if __name__ == '__main__':
    raise SystemExit(main())
