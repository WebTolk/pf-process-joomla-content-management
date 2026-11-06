"""Validate this source pack against explicitly PF-resolved local schemas."""
import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

import yaml
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from policy import resolve_policy, validate
from check_dependencies import load_requirements

ROOT = Path(__file__).resolve().parents[1]
KNOWLEDGE_SOURCE = 'https://github.com/WebTolk/pf-joomla-rest-api-knowledge'
KNOWLEDGE_IDS = {'joomla.rest-api.documentation', 'joomla.rest-api.common'}
REPOSITORY = 'WebTolk/pf-process-joomla-content-management'
UPDATE_MANIFEST = 'updates/joomla-content-management.json'


def check(pf_schemas):
    failures, schema_hashes = [], {}

    def expect(condition, message):
        if not condition:
            failures.append(message)

    registry = Registry()
    for path in pf_schemas.glob('*.json'):
        schema = json.loads(path.read_text(encoding='utf-8-sig'))
        resource = Resource.from_contents(schema)
        registry = registry.with_resource(path.as_uri(), resource)
        if '$id' in schema:
            registry = registry.with_resource(schema['$id'], resource)

    def native(name, data):
        path = pf_schemas / name
        contents = path.read_bytes()
        schema_hashes[name] = hashlib.sha256(contents).hexdigest()
        validator = Draft202012Validator(json.loads(contents), registry=registry)
        for error in validator.iter_errors(data):
            failures.append(name + ': ' + '/'.join(map(str, error.path)) + ': ' + error.message)

    pack = yaml.safe_load((ROOT / 'package.yaml').read_text(encoding='utf-8'))
    process = yaml.safe_load((ROOT / 'processes/joomla-content-management.yaml').read_text(encoding='utf-8'))
    bundle = json.loads((ROOT / 'bundle.json').read_text(encoding='utf-8'))
    native('process-pack-manifest.schema.json', pack)
    native('process-definition.schema.json', process)
    native('process-route-map.schema.json', yaml.safe_load((ROOT / 'examples/process-route.yaml').read_text(encoding='utf-8')))
    expect(pack['version'] == process['version'] == bundle['version'], 'Package, process and bundle versions differ')
    expect(pack.get('type') == 'process_package', 'Native updater requires type: process_package in package.yaml')
    sites = pack.get('update_sites', [])
    expect(len(sites) == 1, 'Declare exactly one stable update site')
    if len(sites) == 1:
        site = sites[0]
        raw = 'https://raw.githubusercontent.com/' + REPOSITORY + '/main/'
        expect(site.get('manifest_url') == raw + UPDATE_MANIFEST, 'Update manifest URL differs from repository feed')
        expect(site.get('changelog_url') == raw + 'docs/CHANGELOG.md', 'Update changelog URL differs')
        expect(site.get('enabled') is True and site.get('channel') == 'stable', 'Enable the stable update channel')
        trust, policy = site.get('trust', {}), site.get('policy', {})
        expect(trust.get('require_https') is True and trust.get('require_sha256') is True, 'Updates require HTTPS and SHA256')
        expect(policy.get('auto_check') is True and policy.get('auto_apply') is False,
               'Check updates without automatically applying them')
        expect('install_path' not in policy, 'Install paths belong to the receiving workplace')
    feed_path = ROOT / UPDATE_MANIFEST
    if feed_path.exists():
        feed = json.loads(feed_path.read_text(encoding='utf-8'))
        native('normalized-update-manifest.schema.json', feed)
        expect(any(s.get('id') == pack['id'] and s.get('type') == 'process_package' for s in feed.get('subjects', [])),
               'Update feed must identify this process_package')
    expect(bool(re.fullmatch(r'1\.0\.0(?:-(?:alpha|dev)\.(?:0|[1-9][0-9]*))?', pack['version'])),
           'Use 1.0.0-alpha.N or 1.0.0-dev.N before the first stable 1.0.0')
    expect(KNOWLEDGE_IDS <= set(pack['dependencies']), 'Native pack lacks required Joomla knowledge dependencies')
    expect(KNOWLEDGE_IDS <= set(process['required_packages']), 'Process lacks required Joomla knowledge packages')
    dependencies = {item['id']: item['constraint'] for item in bundle['required_knowledge_packages']}
    expect(all(dependencies.get(key) == '>=1.1.0 <2.0.0' for key in KNOWLEDGE_IDS), 'Knowledge version constraints differ')
    expect(bundle['knowledge_source'] == KNOWLEDGE_SOURCE, 'Knowledge source differs from the official repository')
    expect('joomla.rest-api.common:common-contract' in bundle['required_knowledge_resources'], 'Missing common-contract resource')
    declared = load_requirements()
    expect({item['id']: item['constraint'] for item in declared['knowledge_packages']} == dependencies,
           'Pinned process dependency constraints differ from updater bundle dependencies')
    expect(set(dependencies) <= set(process['required_packages']) & set(pack['dependencies']),
           'Versioned requirements must also be native process/pack dependency IDs')
    expect(set(bundle['required_knowledge_resources']) == {item['id'] for item in declared['knowledge_resources']},
           'Bundle resources differ from declared process requirements')
    expect({'com_content', 'com_media', 'com_modules'} <= set(declared['core_components']['bootstrap_components']),
           'Core bootstrap must include content, media and modules')
    expect(not (ROOT / 'tools/plan.py').exists(), 'Use the policy validator; do not ship a local planner')

    schemas = sorted((ROOT / 'schemas').glob('*.schema.json'))
    expect(len(schemas) == 6, 'Expected six internal JSON contracts')
    for path in schemas:
        Draft202012Validator.check_schema(json.loads(path.read_text(encoding='utf-8')))
    samples = []
    for kind, filename in [('profile', 'site-profile.json'), ('request', 'request.json'), ('context', 'verified-context.json')]:
        data = json.loads((ROOT / 'examples' / filename).read_text(encoding='utf-8'))
        validate(kind, data)
        samples.append(data)
    expect(resolve_policy(*samples)['status'] == 'resolved', 'Synthetic inputs do not resolve')

    def index(items, label):
        ids = [item['id'] for item in items]
        expect(len(ids) == len(set(ids)), 'Duplicate ' + label + ' ID')
        return {item['id']: item for item in items}

    stages = index(process['stages'], 'stage')
    artifacts = index(process['artifact_definitions'], 'artifact')
    gates = index(process['gates'], 'gate')
    edges = {}
    for sid, stage in stages.items():
        outcomes = stage.get('outcomes', [])
        index(outcomes, sid + ' outcome')
        edges[sid] = {item['next_stage'] for item in outcomes if item.get('next_stage')}
        expect(edges[sid] <= stages.keys(), 'Unknown branch destination in ' + sid)
        for field in ('required_inputs', 'produced_artifacts'):
            expect(set(stage.get(field, [])) <= artifacts.keys(), 'Unknown artifact in ' + sid + ':' + field)
        for field in ('entry_gates', 'exit_gates'):
            expect(set(stage.get(field, [])) <= gates.keys(), 'Unknown gate in ' + sid + ':' + field)
    for gate in gates.values():
        expect(set(gate.get('artifacts', [])) <= artifacts.keys(), 'Unknown gate artifact in ' + gate['id'])
    expect(set(process.get('required_artifacts', [])) <= artifacts.keys(), 'Unknown final artifact')

    def reachable(start):
        visited, pending = set(), [start]
        while pending:
            node = pending.pop()
            if node not in visited:
                visited.add(node)
                pending.extend(edges.get(node, ()))
        return visited

    expect(process['initial_stage'] in stages, 'Initial stage is absent')
    expect(reachable(process['initial_stage']) == set(stages), 'Graph has unreachable stages')
    expect(all('finish' in reachable(sid) for sid in stages), 'A stage cannot reach finish')

    public_files = [ROOT / name for name in ('README.md', 'bundle.json', 'package.yaml', 'requirements.txt')]
    for folder in ('docs', 'examples', 'prompts', 'processes', 'schemas', 'tests', 'tools'):
        public_files.extend(path for path in (ROOT / folder).rglob('*') if path.is_file() and path.suffix in ('.md', '.json', '.yaml', '.py', '.txt'))
    for path in public_files:
        text = path.read_text(encoding='utf-8')
        relative = path.relative_to(ROOT).as_posix()
        expect(not re.search(r'(?i)\b[a-z]:[\\/]', text), 'Private absolute path in ' + relative)
        if path.suffix != '.md':
            continue
        for target in re.findall(r'\[[^\]]*\]\(([^)]+)\)', text):
            parsed = urlsplit(target)
            if parsed.scheme or not parsed.path:
                continue
            resolved = (path.parent / unquote(parsed.path)).resolve()
            expect(resolved.is_relative_to(ROOT) and resolved.exists(), 'Broken local link in ' + relative + ': ' + target)
    return {'status': 'failed' if failures else 'passed', 'version': pack['version'],
            'stages': len(stages), 'internal_schemas': len(schemas),
            'knowledge_source': KNOWLEDGE_SOURCE, 'pf_schema_hashes': schema_hashes,
            'failures': failures}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pf-schemas', required=True, type=Path)
    args = parser.parse_args()
    result = check(args.pf_schemas.resolve())
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result['status'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
