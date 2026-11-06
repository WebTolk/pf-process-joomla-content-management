"""Check declared dependencies / Проверить объявленные зависимости (read only)."""
import argparse
import copy
import json
import re
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator, ValidationError

ROOT = Path(__file__).resolve().parents[1]
PROCESS = ROOT / 'processes/joomla-content-management.yaml'


def load_requirements(process_path=PROCESS, *, capsule_path=None):
    if capsule_path:
        capsule = yaml.safe_load(Path(capsule_path).read_text(encoding='utf-8-sig'))
        parameters = capsule['execution_contract']['parameters']
    else:
        process = yaml.safe_load(Path(process_path).read_text(encoding='utf-8-sig'))
        parameters = process['parameters']
    requirements = parameters['joomla_content_management']['dependencies']
    schema = json.loads((ROOT / 'schemas/dependencies.schema.json').read_text(encoding='utf-8'))
    Draft202012Validator(schema).validate(requirements)
    for entries in (requirements['knowledge_packages'], requirements['knowledge_resources'],
                    requirements['core_components']['catalog']):
        if len({item['id'] for item in entries}) != len(entries):
            raise ValueError('Duplicate dependency ID / Повтор ID зависимости')
    if not set(requirements['core_components']['bootstrap_components']) <= {item['id'] for item in requirements['core_components']['catalog']}:
        raise ValueError('Bootstrap component missing from catalog / Начальный компонент отсутствует в каталоге')
    return requirements


def version_satisfies(version, constraint):
    # This contract deliberately accepts released three-part versions only.
    if not re.fullmatch(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)', version):
        return False
    lower, upper = constraint.split()
    parts = lambda value: tuple(map(int, value.split('.')))
    return parts(lower[2:]) <= parts(version) < parts(upper[1:])


def assess(context, *, requirements=None, components=(), excluded=(), profile=None, requested_components=()):
    """A verified PF projection is input evidence, never an access grant."""
    declared = requirements if requirements is not None else load_requirements()
    required = copy.deepcopy({key: declared[key] for key in ('knowledge_packages', 'knowledge_resources')})
    version = context.get('joomla_version', '')
    if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version):
        raise ValueError('Verify deployed Joomla version / Подтвердите версию Joomla')
    for resource in required['knowledge_resources']:
        if resource.get('version') == 'deployed_joomla':
            resource['version'] = version
    catalog = {item['id']: item for item in declared['core_components']['catalog']}
    excluded = set(excluded)
    issues, platforms = [], []
    parent = (profile or {}).get('joomla_platform_id')
    if not parent and len(context.get('platforms', [])) == 1:
        parent = context['platforms'][0]

    def issue(code, dependency_id, action, **details):
        issues.append(dict(code=code, id=dependency_id, action=action, **details))

    for component in sorted(set(requested_components) & excluded):
        issue('required_component_excluded', component, 'resolve_operator_exclusion')
    for component in sorted((set(components) | set(requested_components)) - excluded):
        binding = (profile or {}).get('components', {}).get(component, {})
        entry = catalog.get(component)
        if entry is None and not binding.get('platform_id'):
            issue('component_mapping_required', component, 'resolve_component_contract')
            continue
        if entry is None:
            entry = dict(platform_id=binding['platform_id'])
            required['knowledge_resources'].extend(dict(id=rid) for rid in binding.get('knowledge', {}))
        platform = binding.get('platform_id', entry['platform_id'])
        platforms.append(dict(component=component, id=platform, parent=parent))
        package = entry.get('knowledge_package')
        if package:
            required['knowledge_packages'].append(dict(id=package, constraint=declared['component_package_constraint']))
            required['knowledge_resources'].append(dict(id=package + ':contract-' + version.replace('.', '-'), version=version))

    for name in ('knowledge_packages', 'knowledge_resources'):
        required[name] = list({item['id']: item for item in required[name]}.values())
    required['platform_contracts'] = platforms
    packages = {}
    for item in context.get('packages', []):
        if item['id'] in packages:
            issue('ambiguous_package', item['id'], 'resolve_context_conflict')
        packages[item['id']] = item.get('version', '')
    resources = {}
    for item in context.get('resources', []):
        if item['id'] in resources:
            issue('ambiguous_resource', item['id'], 'resolve_context_conflict')
        resources[item['id']] = item
    for item in required['knowledge_packages']:
        current = packages.get(item['id'])
        if current is None:
            issue('package_not_selected', item['id'], 'resolve_install_or_bind', constraint=item['constraint'])
        elif not version_satisfies(current, item['constraint']):
            issue('package_version_mismatch', item['id'], 'update_or_select_compatible', constraint=item['constraint'], current=current)
    for item in required['knowledge_resources']:
        current = resources.get(item['id'])
        if current is None:
            issue('resource_not_selected', item['id'], 'resolve_and_select_resource', version=item.get('version'))
        elif item.get('version') and current.get('version') != item['version']:
            issue('resource_version_mismatch', item['id'], 'select_exact_resource', version=item['version'], current=current.get('version'))
    parents = context.get('subplatforms', {})
    for item in platforms:
        ancestor, seen = item['id'], set()
        while ancestor in parents and ancestor not in seen and ancestor != parent:
            seen.add(ancestor)
            ancestor = parents[ancestor]
        if not parent or parent not in context.get('platforms', []) or ancestor != parent or item['id'] == parent:
            issue('subplatform_not_selected', item['id'], 'resolve_and_bind_subplatform', component=item['component'], parent=parent)
    return dict(schema_version=1, status='blocked' if issues else 'ready', scope='dependency_check_only',
                context_id=context.get('context_id'), required=required, excluded_components=sorted(excluded), issues=issues)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--context', type=Path, required=True, help='Verified PF context projection / Проверенная проекция PF')
    parser.add_argument('--capsule', type=Path, help='Verified immutable Work capsule / Проверенная неизменяемая капсула Work')
    parser.add_argument('--profile', type=Path, help='Verified site profile with actual platform IDs / Проверенный профиль сайта')
    parser.add_argument('--components', nargs='*', help='Verified enabled core inventory; omitted = bootstrap trio / Подтверждённый состав ядра')
    parser.add_argument('--exclude-component', action='append', default=[], help='Operator exclusion / Исключение оператора')
    parser.add_argument('--required-component', action='append', default=[], help='Component used by this operation / Компонент текущей операции')
    args = parser.parse_args()
    try:
        declared = load_requirements(capsule_path=args.capsule)
        result = assess(json.loads(args.context.read_text(encoding='utf-8-sig')), requirements=declared,
                        components=args.components if args.components is not None else declared['core_components']['bootstrap_components'],
                        excluded=args.exclude_component,
                        requested_components=args.required_component,
                        profile=json.loads(args.profile.read_text(encoding='utf-8-sig')) if args.profile else None)
    except (ValueError, KeyError, TypeError, OSError, ValidationError, yaml.YAMLError) as error:
        result = dict(status='blocked', scope='dependency_check_only', issues=[dict(code='invalid_dependency_input', message=str(error))])
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['status'] == 'ready' else 1


if __name__ == '__main__':
    raise SystemExit(main())
