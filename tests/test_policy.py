import copy
import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('policy', ROOT / 'tools/policy.py')
policy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.p, self.r, self.c = [json.loads((ROOT/'examples'/n).read_text(encoding='utf-8')) for n in ('site-profile.json','request.json','verified-context.json')]

    def result(self): return policy.resolve_policy(self.p,self.r,self.c)
    def blocked(self, code):
        r=self.result()
        self.assertEqual(r['status'],'blocked',r)
        self.assertEqual(r['issues'][0]['code'],code,r)

    def test_three_components_and_hybrid_transport(self):
        r=self.result(); self.assertEqual(r['status'],'resolved',r)
        article,shop,project=r['outputs']
        self.assertEqual(article['transports']['write']['kind'],'rest')
        self.assertEqual(article['transports']['media']['kind'],'browser')
        self.assertIsNone(shop['media'][0]['destination_path'])
        self.assertTrue(shop['media'][0]['server_transformation_pending'])
        self.assertEqual(project['transports']['write']['kind'],'browser')

    def test_section_overrides_and_empty_collections(self):
        self.r['outputs']=self.r['outputs'][:1]; self.r['outputs'][0]['section']='contacts'
        p=self.result()['outputs'][0]
        self.assertEqual(p['effective_rules']['presentation']['allowed_css_classes'],[])
        self.assertEqual(p['effective_rules']['presentation']['shortcodes'],{})
        self.assertEqual(p['provenance']['presentation.allowed_css_classes'],'section:contacts')

    def test_component_knowledge_missing(self):
        self.c['resources']=[x for x in self.c['resources'] if x['id']!='site.example:com_swjprojects-data']
        self.blocked('knowledge_missing')

    def test_unregistered_subplatform(self):
        del self.c['subplatforms']['platform.joomla.com_jshopping']; self.blocked('subplatform_missing')

    def test_missing_package(self):
        self.c['packages']=self.c['packages'][:1]; self.blocked('dependency_missing')

    def test_browser_only(self):
        self.c['providers']=['browser']; self.assertEqual(self.result()['outputs'][0]['transports']['write']['kind'],'browser')

    def test_no_transport(self):
        self.c['providers']=[]; self.blocked('transport_missing')

    def test_interactive_questions(self):
        self.r['source']={'kind':'interactive'}; self.r['authorization_ref']='absent'
        self.assertEqual(self.result()['status'],'needs_input')

    def test_scheduled_requires_occurrence(self):
        self.r['source']={'kind':'schedule','process_id':'schedule-process'}; self.blocked('schema_violation')

    def test_override_is_constrained(self):
        self.r['outputs'][0]['rule_overrides']={'media':{'roles':{'hero':{'storage_owner':'component'}}}}
        self.blocked('override_forbidden')

    def test_ratio_conflict(self):
        self.r['outputs'][0]['rule_overrides']={'media':{'roles':{'hero':{'width':1000}}}}
        self.blocked('media_ratio_conflict')

    def test_component_storage_removes_inherited_folder(self):
        del self.p['components']['com_jshopping']['rules']['media']['roles']['hero']['folder_template']
        self.blocked('ownership_conflict')

    def test_conversion_plugin_does_not_own_resize_or_crop(self):
        asset = self.result()['outputs'][1]['media'][0]
        self.assertEqual(asset['server_steps'], ['convert'])
        for step in ('resize', 'crop', 'optimize'):
            self.assertEqual(asset['policy']['processing'][step]['owner'], 'agent')

    def test_server_conversion_requires_pinned_knowledge(self):
        policy = self.p['components']['com_jshopping']['rules']['media']['roles']['hero']
        policy['processing']['convert']['knowledge_resource'] = 'missing:plugin'
        self.blocked('transform_knowledge_missing')

    def test_changed_format_requires_conversion_owner(self):
        self.r['outputs'] = self.r['outputs'][:1]
        self.p['rules']['media']['roles']['hero']['processing']['convert'] = {'owner': 'none'}
        self.blocked('conversion_unowned')

    def test_path_traversal(self):
        self.p['rules']['media']['roles']['hero']['folder_template']='../outside'; self.blocked('unsafe_media_path')

    def test_duplicate_and_null_inputs(self):
        self.r['outputs'].append(copy.deepcopy(self.r['outputs'][0])); self.blocked('duplicate_output')

    def test_section_cycle(self):
        self.p['sections']['blog']['parent']='blog'; self.blocked('section_cycle')

    def test_matching_retry_and_ambiguous_write(self):
        self.r['outputs']=self.r['outputs'][:1]
        o=self.result()['outputs'][0]; key=o['idempotency_key']
        ledger={key:{'fingerprint':o['fingerprint'],'state':'verified'}}
        self.assertEqual(policy.resolve_policy(self.p,self.r,self.c,ledger)['outputs'][0]['disposition'],'already_verified')
        ledger[key]['state']='uncertain'
        self.assertEqual(policy.resolve_policy(self.p,self.r,self.c,ledger)['issues'][0]['code'],'reconciliation_required')

    def test_changed_policy_does_not_skip_verification(self):
        self.r['outputs']=self.r['outputs'][:1]
        o=self.result()['outputs'][0]; ledger={o['idempotency_key']:{'fingerprint':o['fingerprint'],'state':'verified'}}
        self.p['rules']['media']['roles']['hero']['quality']=80
        self.assertEqual(policy.resolve_policy(self.p,self.r,self.c,ledger)['issues'][0]['code'],'idempotency_conflict')


if __name__=='__main__': unittest.main()
