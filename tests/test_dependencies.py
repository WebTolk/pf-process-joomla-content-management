import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from check_dependencies import assess, load_requirements, version_satisfies
import policy


class DependencyTests(unittest.TestCase):
    def setUp(self):
        self.context = json.loads((ROOT / 'examples/verified-context.json').read_text(encoding='utf-8'))
        for name in ('content', 'media', 'modules'):
            self.context['packages'].append(dict(id='joomla.rest-api.' + name, version='1.1.0'))
            rid = 'joomla.rest-api.' + name + ':contract-6-2-0'
            self.context['resources'] = [item for item in self.context['resources'] if item['id'] != rid]
            self.context['resources'].append(dict(id=rid, version='6.2.0', sha256='0' * 64))
            self.context['subplatforms']['platform.joomla-' + name] = 'platform.joomla'

    def issues(self, **kwargs):
        return assess(self.context, **kwargs)['issues']

    def test_declaration_is_used_for_required_versions(self):
        declared = copy.deepcopy(load_requirements())
        declared['knowledge_packages'][0]['constraint'] = '>=1.2.0 <2.0.0'
        report = assess(self.context, requirements=declared)
        self.assertEqual(report['issues'][0]['id'], 'joomla.rest-api.documentation')
        self.assertEqual(report['issues'][0]['constraint'], '>=1.2.0 <2.0.0')

    def test_policy_uses_pinned_requirements_instead_of_changed_pack_defaults(self):
        declared = copy.deepcopy(load_requirements())
        declared['knowledge_packages'][0]['constraint'] = '>=1.2.0 <2.0.0'
        profile = json.loads((ROOT / 'examples/site-profile.json').read_text(encoding='utf-8'))
        request = json.loads((ROOT / 'examples/request.json').read_text(encoding='utf-8'))
        report = policy.resolve_policy(profile, request, self.context, requirements=declared)
        self.assertEqual(report['issues'][0]['code'], 'dependency_missing')
        self.assertEqual(report['issues'][0]['path'], 'joomla.rest-api.documentation')
        self.assertIn('>=1.2.0', report['issues'][0]['message'])

    def test_policy_requires_the_declared_documentation_resource(self):
        profile = json.loads((ROOT / 'examples/site-profile.json').read_text(encoding='utf-8'))
        request = json.loads((ROOT / 'examples/request.json').read_text(encoding='utf-8'))
        self.context['resources'] = [item for item in self.context['resources'] if item['id'] != 'joomla.rest-api.documentation:rest-api-docs']
        report = policy.resolve_policy(profile, request, self.context)
        self.assertEqual(report['issues'][0]['code'], 'knowledge_missing')

    def test_policy_rejects_a_documentation_resource_for_another_joomla_version(self):
        profile = json.loads((ROOT / 'examples/site-profile.json').read_text(encoding='utf-8'))
        request = json.loads((ROOT / 'examples/request.json').read_text(encoding='utf-8'))
        next(item for item in self.context['resources'] if item['id'] == 'joomla.rest-api.documentation:rest-api-docs')['version'] = '6.1.3'
        report = policy.resolve_policy(profile, request, self.context)
        self.assertEqual(report['issues'][0]['code'], 'knowledge_version_mismatch')

    def test_effective_inherited_bindings_need_no_direct_project_list(self):
        self.context['subplatforms']['platform.joomla-content'] = 'platform.intermediate'
        self.context['subplatforms']['platform.intermediate'] = 'platform.joomla'
        before = copy.deepcopy(self.context)
        self.assertEqual(assess(self.context, components=['com_content', 'com_media', 'com_modules'])['status'], 'ready')
        self.assertEqual(self.context, before)

    def test_reports_all_missing_base_packages_and_resources(self):
        self.context['packages'] = []
        self.context['resources'] = []
        report = assess(self.context)
        self.assertEqual(len(report['issues']), 4)
        self.assertEqual({item['id'] for item in report['required']['knowledge_packages']},
                         {'joomla.rest-api.documentation', 'joomla.rest-api.common'})

    def test_installed_available_is_not_selected(self):
        self.context['available_packages'] = copy.deepcopy(self.context['packages'])
        self.context['packages'] = []
        self.assertTrue(any(item['code'] == 'package_not_selected' for item in self.issues()))

    def test_outdated_and_incompatible_versions_require_update_or_selection(self):
        self.context['packages'][0]['version'] = '1.0.0'
        self.context['packages'][1]['version'] = '2.0.0'
        issues = self.issues()
        self.assertEqual(len(issues), 2)
        self.assertTrue(all(item['action'] == 'update_or_select_compatible' for item in issues))

    def test_prerelease_and_malformed_versions_are_not_stable_dependencies(self):
        for version in ('1.1.0-alpha.1', '1.1', '01.1.0', ''):
            self.assertFalse(version_satisfies(version, '>=1.1.0 <2.0.0'))

    def test_component_knowledge_is_selected_for_exact_deployed_version(self):
        item = next(item for item in self.context['resources'] if item['id'] == 'joomla.rest-api.content:contract-6-2-0')
        item['version'] = '6.1.3'
        self.assertEqual(self.issues(components=['com_content'])[0]['code'], 'resource_version_mismatch')

    def test_existing_project_platform_id_overrides_catalog_without_duplicate(self):
        profile = dict(joomla_platform_id='platform.joomla', components={'com_content': {'platform_id': 'platform.joomla.com_content'}})
        self.assertEqual(assess(self.context, components=['com_content'], profile=profile)['status'], 'ready')

    def test_module_exclusion_removes_only_its_dependency_requirements(self):
        self.context['packages'] = [item for item in self.context['packages'] if item['id'] != 'joomla.rest-api.modules']
        report = assess(self.context, components=['com_content', 'com_modules'], excluded=['com_modules'])
        self.assertEqual(report['status'], 'ready')
        self.assertNotIn('joomla.rest-api.modules', {item['id'] for item in report['required']['knowledge_packages']})

    def test_current_operation_cannot_use_an_excluded_component(self):
        issues = self.issues(components=['com_modules'], excluded=['com_modules'], requested_components=['com_modules'])
        self.assertEqual(issues[0]['code'], 'required_component_excluded')

    def test_service_component_requires_platform_without_invented_rest_package(self):
        self.context['subplatforms']['platform.joomla-cache'] = 'platform.joomla'
        report = assess(self.context, components=['com_cache'])
        self.assertEqual(report['status'], 'ready')
        self.assertEqual(len(report['required']['knowledge_packages']), 2)

    def test_unknown_core_component_requires_discovery(self):
        self.assertEqual(self.issues(components=['com_unknown'])[0]['code'], 'component_mapping_required')

    def test_new_component_can_use_a_verified_profile_binding(self):
        self.context['subplatforms']['platform.verified-component'] = 'platform.joomla'
        profile = dict(joomla_platform_id='platform.joomla', components={'com_unknown': dict(platform_id='platform.verified-component')})
        self.assertEqual(assess(self.context, components=['com_unknown'], profile=profile)['status'], 'ready')

    def test_parent_cycle_is_blocked(self):
        self.context['subplatforms']['platform.joomla-content'] = 'platform.cycle'
        self.context['subplatforms']['platform.cycle'] = 'platform.joomla-content'
        self.assertEqual(self.issues(components=['com_content'])[0]['code'], 'subplatform_not_selected')

    def test_ambiguous_versions_are_blocked(self):
        self.context['packages'].append(dict(id='joomla.rest-api.common', version='1.0.0'))
        self.assertTrue(any(item['code'] == 'ambiguous_package' for item in self.issues()))


if __name__ == '__main__':
    unittest.main()
