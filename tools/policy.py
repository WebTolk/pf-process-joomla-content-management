"""Validate inputs and resolve inherited policy. Scheduling belongs to ProcessForge."""
import argparse
import copy
import hashlib
import json
import re
from pathlib import Path, PurePosixPath

import yaml
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]


class Blocked(ValueError):
    def __init__(self, code, path, message):
        self.item = dict(code=code, path=path, message=message)
        super().__init__(message)


def require(ok, code, path, message):
    if not ok:
        raise Blocked(code, path, message)


def validate(kind, data):
    schema = json.loads((ROOT / 'schemas' / (kind + '.schema.json')).read_text(encoding='utf-8'))
    errors = sorted(Draft202012Validator(schema).iter_errors(data), key=lambda e: str(list(e.path)))
    if errors:
        err = errors[0]
        raise Blocked('schema_violation', '/'.join(map(str, err.path)), err.message)


def merge(base, overlay, source, provenance, prefix='', allowed=None):
    """Object merge; arrays/scalars replace. Every assigned leaf has provenance."""
    for key, value in overlay.items():
        path = f'{prefix}.{key}' if prefix else key
        if value == {'$remove': True}:
            require(allowed is None or path in allowed, 'override_forbidden', path, 'Removal is not permitted by the site profile')
            require(key in base, 'unknown_removal', path, 'Cannot remove an absent inherited rule')
            del base[key]
            for previous in list(provenance):
                if previous == path or previous.startswith(path + '.'):
                    del provenance[previous]
            provenance[path] = source + ':removed'
            continue
        if isinstance(value, dict):
            require(key not in base or isinstance(base[key], dict), 'type_conflict', path, 'Rule changes value type')
            base.setdefault(key, {})
            merge(base[key], value, source, provenance, path, allowed)
        else:
            require(value is not None, 'null_rule', path, 'Use an explicit value; null has no inheritance meaning')
            require(allowed is None or path in allowed, 'override_forbidden', path, 'Job override is not permitted by the site profile')
            base[key] = copy.deepcopy(value)
            provenance[path] = source


def safe_path(value):
    p = PurePosixPath(value)
    return bool(value) and not p.is_absolute() and not any(x in value for x in ('\\', ':', '%', '?', '#')) and '..' not in p.parts


def validate_result(result, request=None):
    """Check the result and correlation; evidence bytes still need independent verification."""
    validate('result', result)
    outputs = result['outputs']
    ids = [item['output_id'] for item in outputs]
    require(len(ids) == len(set(ids)), 'duplicate_output', 'outputs', 'Result output IDs must be unique')
    if result['status'] == 'needs_input':
        require(result['source']['kind'] == 'interactive', 'unattended_questions', 'status', 'Unattended invocations return blocked with questions')
    if result['status'] in ('blocked', 'needs_input'):
        require(bool(result['issues'] or result.get('questions')), 'missing_reason', 'issues', 'Explain why execution cannot proceed')
        require(all(item['write_state'] == 'not_attempted' and item['status'] != 'verified' for item in outputs),
                'partial_required', 'status', 'Writes or completed outputs require a partial result')
    if any(item['write_state'] == 'uncertain' for item in outputs):
        require(result['status'] == 'partial' and result['retry'] == 'reconcile_first',
                'reconciliation_required', 'retry', 'An uncertain write must be reconciled before retry')
        require(all(item['status'] != 'verified' for item in outputs if item['write_state'] == 'uncertain'),
                'unverified_write', 'outputs', 'An uncertain write cannot be verified')
    for item in outputs:
        if item['status'] == 'verified':
            require(not item['issues'], 'verified_with_issues', item['output_id'], 'Resolve output issues before declaring verification')
    if request is None:
        require(result['status'] in ('blocked', 'needs_input') and not outputs,
                'request_required', 'request', 'Only rejected intake may omit an accepted request')
        return result
    validate('request', request)
    require(result['request_id'] == request['request_id'] and result['source'] == request['source'],
            'correlation_mismatch', 'source', 'Return the exact accepted request and invocation identity')
    expected = {item['output_id']: item for item in request['outputs']}
    require(len(expected) == len(request['outputs']), 'duplicate_output', 'request.outputs', 'Request output IDs must be unique')
    require(set(ids) == set(expected), 'output_coverage', 'outputs', 'Account for every requested output exactly once')
    for item in outputs:
        oid = item['output_id']
        requested = expected[oid]
        key = request['site_id'] + ':' + request['idempotency_key'] + ':' + oid
        require(item['idempotency_key'] == key, 'idempotency_mismatch', oid, 'Return the requested output idempotency key')
        if requested['operation'] == 'update' and item.get('entity_id'):
            require(item['entity_id'] == requested['target_id'], 'target_mismatch', oid, 'Update result names a different entity')
        if item['status'] != 'verified':
            continue
        mode = requested['publication_mode']
        if mode in ('publish', 'draft'):
            require(item['actual_state'] == ('published' if mode == 'publish' else 'draft'),
                    'state_mismatch', oid, 'Verified state must match requested publication mode')
        if mode == 'publish' or item['actual_state'] == 'published':
            require(item['checks']['frontend'] == 'passed' and bool(item.get('url')),
                    'frontend_required', oid, 'Published content needs a verified frontend URL')
        if requested['media']:
            require(item['checks']['media'] == 'passed', 'media_required', oid, 'Requested media require actual verification')
    return result


def resolve_policy(profile, request, context, ledger=None, *, requirements=None):
    """context must be produced from verified PF resolution by the invoking agent."""
    result = dict(schema_version='1.0', request_id=request.get('request_id', ''), status='blocked', outputs=[], issues=[])
    try:
        for name, data in [('profile', profile), ('request', request), ('context', context)]:
            validate(name, data)
        result['source'] = request['source']
        result['context_id'] = context['context_id']
        require(request['site_id'] == profile['site_id'] == context['site_id'], 'site_mismatch', 'site_id', 'Request, profile and PF context must name the same site')
        require(profile['joomla_version'] == context['joomla_version'], 'version_mismatch', 'joomla_version', 'Resolve knowledge for the deployed Joomla version')
        require(profile['joomla_platform_id'] in context['platforms'], 'platform_missing', 'joomla_platform_id', 'Joomla platform is absent from the verified context')
        resources = {x['id']: x for x in context['resources']}
        packages = {x['id']: x['version'] for x in context['packages']}
        require(len(resources) == len(context['resources']) and len(packages) == len(context['packages']), 'duplicate_binding', 'context', 'Context resource and package IDs must be unique')
        if requirements is None:
            declaration = yaml.safe_load((ROOT / 'processes/joomla-content-management.yaml').read_text(encoding='utf-8'))
            requirements = declaration['parameters']['joomla_content_management']['dependencies']
        validate('dependencies', requirements)
        dependencies = requirements['knowledge_packages']
        for dependency in dependencies:
            package, constraint = dependency['id'], dependency['constraint']
            version = packages.get(package, '')
            parts = version.split('.')
            lower, upper = constraint.split()
            require(bool(re.fullmatch(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)', version))
                    and tuple(map(int, lower[2:].split('.'))) <= tuple(map(int, parts)) < tuple(map(int, upper[1:].split('.'))),
                    'dependency_missing', package, 'Required knowledge package version is ' + constraint)
        base_resources = {item['id'] for item in requirements['knowledge_resources']}
        require(base_resources <= resources.keys(), 'knowledge_missing', 'dependencies',
                'Resolve required process resources through PF: ' + ', '.join(sorted(base_resources - resources.keys())))
        for dependency in requirements['knowledge_resources']:
            if dependency.get('version') == 'deployed_joomla':
                require(resources[dependency['id']]['version'] == context['joomla_version'],
                        'knowledge_version_mismatch', dependency['id'], 'Select the deployed Joomla resource version')
        seen = set()
        paths = set()
        for output in request['outputs']:
            oid = output['output_id']
            require(oid not in seen, 'duplicate_output', oid, 'Output IDs must be unique')
            seen.add(oid)
            cid = output['component']
            require(cid in profile['components'], 'component_missing', cid, 'Register the component as a Joomla subplatform and bind knowledge')
            component = profile['components'][cid]
            require(context['subplatforms'].get(component['platform_id']) == profile['joomla_platform_id'], 'subplatform_missing', cid, 'Component must be bound as a Joomla subplatform in PF')
            required = set(component['knowledge']) | base_resources
            require(required <= resources.keys(), 'knowledge_missing', cid, 'Missing pinned component resources: ' + ', '.join(sorted(required - resources.keys())))
            require({'data', 'processing', 'content'} <= set(component['knowledge'].values()), 'knowledge_roles_missing', cid, 'Declare data/form, processing and content knowledge')
            rules, provenance = {}, {}
            merge(rules, profile['rules'], 'site', provenance)
            merge(rules, component['rules'], 'component:' + cid, provenance)
            section = output['section']
            chain = []
            while section:
                require(section not in chain, 'section_cycle', section, 'Section inheritance cycle')
                require(section in profile['sections'], 'section_missing', section, 'Declare the destination section')
                item = profile['sections'][section]
                require(item['component'] == cid, 'section_component_mismatch', section, 'Section belongs to a different component')
                chain.append(section)
                section = item.get('parent', '')
            for sid in reversed(chain):
                merge(rules, profile['sections'][sid]['rules'], 'section:' + sid, provenance)
            merge(rules, output.get('rule_overrides', {}), 'job:' + oid, provenance, allowed=profile['job_override_keys'])
            validate('rules', rules)
            policy_resources = {rules['presentation']['html_policy_resource']}
            for shortcode in rules['presentation']['shortcodes'].values():
                policy_resources.add(shortcode['knowledge_resource'])
                require(cid in shortcode['components'], 'shortcode_context_mismatch', oid, 'Shortcode is not documented for this component')
            require(policy_resources <= resources.keys(), 'knowledge_missing', oid, 'Resolve effective HTML and shortcode knowledge')
            required |= policy_resources
            auth = profile['authorizations'].get(request['authorization_ref'])
            require(auth and cid in auth['components'] and output['operation'] in auth['operations'] and output['publication_mode'] in auth['modes'], 'authorization_missing', oid, 'No matching scoped project authorization')
            key = profile['site_id'] + ':' + request['idempotency_key'] + ':' + oid
            fingerprint = hashlib.sha256(json.dumps([output, rules, component, context['resources'], profile['joomla_version']], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
            prior = (ledger or {}).get(key)
            if prior:
                require(prior.get('fingerprint') == fingerprint, 'idempotency_conflict', oid, 'The same key was used for different input')
                require(prior.get('state') == 'verified', 'reconciliation_required', oid, 'Prior write is uncertain or incomplete; independently read before retry')
            ops = ['discover', 'read', 'write', 'verify']
            if output['media']:
                ops += ['media']
            if output['publication_mode'] == 'publish':
                ops += ['publish']
            transports = {}
            for op in ops:
                for transport in rules['transport_order']:
                    config = component['transports'].get(transport)
                    if not config or op not in config['operations'] or not config['enabled']:
                        continue
                    if config['provider_ref'] not in context['providers']:
                        continue
                    if not set(config['knowledge_resources']) <= resources.keys():
                        continue
                    required.update(config['knowledge_resources'])
                    transports[op] = dict(kind=transport, provider_ref=config['provider_ref'], knowledge_resources=config['knowledge_resources'])
                    break
                require(op in transports, 'transport_missing', oid + ':' + op, 'No authorized documented provider for the operation')
            assets = []
            for asset in output['media']:
                role = asset['role']
                require(role in rules['media']['roles'], 'media_role_missing', oid, 'Declare rules for the media role: ' + role)
                policy = copy.deepcopy(rules['media']['roles'][role])
                require(asset['source_format'] in policy['source_formats'], 'source_format', asset['asset_id'], 'Source image format is not allowed')
                width, height = policy['width'], policy['height']
                x, y = policy['aspect_ratio']
                require(width * y == height * x, 'media_ratio_conflict', role, 'Dimensions contradict aspect ratio')
                server_steps = []
                for step, binding in policy['processing'].items():
                    if binding['owner'] in ('plugin', 'component'):
                        ref = binding.get('knowledge_resource', '')
                        require(ref in resources, 'transform_knowledge_missing', role + ':' + step, 'Server transformation requires pinned knowledge and later readback')
                        required.add(ref)
                        server_steps.append(step)
                if asset['source_format'] != policy['target_format']:
                    require(policy['processing']['convert']['owner'] != 'none', 'conversion_unowned', role, 'Source and target formats differ but no conversion owner is declared')
                if policy['storage_owner'] == 'agent':
                    require('folder_template' in policy, 'folder_rules_missing', role, 'Agent-owned storage requires a folder naming template')
                    folder = policy['folder_template'].replace('{section}', output['section']).replace('{output_id}', oid)
                    require('{' not in folder and safe_path(folder), 'unsafe_media_path', role, 'Folder must be a safe site-relative path with known placeholders')
                    require(policy['filename_owner'] == 'agent', 'ownership_conflict', role, 'Agent storage requires explicit agent filename ownership in v1')
                    require('filename_template' in policy, 'filename_rules_missing', role, 'Agent filenames require a naming template')
                    filename = policy['filename_template'].replace('{asset_id}', asset['asset_id']).replace('{format}', policy['target_format'])
                    require('{' not in filename and '/' not in filename and safe_path(filename), 'unsafe_media_path', role, 'Filename must be a safe single path segment')
                    path = folder.rstrip('/') + '/' + filename
                    require(path not in paths, 'media_collision', path, 'Multiple assets resolve to the same path')
                    paths.add(path)
                else:
                    require('folder_template' not in policy, 'ownership_conflict', role, 'Component-owned storage must not carry an inherited agent folder template')
                    require(policy['filename_owner'] != 'component' or 'filename_template' not in policy, 'ownership_conflict', role, 'Component filenames must not carry an inherited agent naming template')
                    path = None
                assets.append(dict(asset_id=asset['asset_id'], policy=policy, destination_path=path, server_transformation_pending=bool(server_steps), server_steps=server_steps))
            result['outputs'].append(dict(output_id=oid, idempotency_key=key, fingerprint=fingerprint, disposition='already_verified' if prior else 'prepare', effective_rules=rules, provenance=provenance, transports=transports, media=assets, knowledge=[resources[x] for x in sorted(required)]))
        result['status'] = 'resolved'
    except Blocked as exc:
        result['issues'].append(exc.item)
        result['status'] = 'needs_input' if request.get('source', {}).get('kind') == 'interactive' else 'blocked'
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('profile', 'request', 'context'):
        parser.add_argument('--' + key, required=True, type=Path)
    parser.add_argument('--ledger', type=Path)
    parser.add_argument('--capsule', type=Path, help='Verified immutable Work capsule with pinned dependency parameters')
    args = parser.parse_args()
    read = lambda p: json.loads(p.read_text(encoding='utf-8'))
    pinned = None
    if args.capsule:
        capsule = yaml.safe_load(args.capsule.read_text(encoding='utf-8-sig'))
        pinned = capsule['execution_contract']['parameters']['joomla_content_management']['dependencies']
    result = resolve_policy(read(args.profile), read(args.request), read(args.context), read(args.ledger) if args.ledger else None, requirements=pinned)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['status'] == 'resolved' else 2


if __name__ == '__main__':
    raise SystemExit(main())
