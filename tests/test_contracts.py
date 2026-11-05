import copy
import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('policy', ROOT / 'tools/policy.py')
policy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)


class ResultContractTests(unittest.TestCase):
    def setUp(self):
        self.request = json.loads((ROOT / 'examples/request.json').read_text(encoding='utf-8'))
        self.request['outputs'] = self.request['outputs'][:1]
        output = self.request['outputs'][0]
        output['publication_mode'] = 'publish'
        self.result = dict(schema_version='1.0', request_id=self.request['request_id'],
            source=copy.deepcopy(self.request['source']), context_id='verified-context',
            status='succeeded', knowledge=[dict(id='common', version='1.1.0', sha256='a' * 64)],
            policy_artifact=dict(ref='policy.json', sha256='b' * 64), issues=[], retry='none',
            outputs=[dict(output_id=output['output_id'], status='verified', write_state='confirmed',
                entity_id='100', actual_state='published', url='https://example.invalid/article',
                idempotency_key=self.request['site_id'] + ':' + self.request['idempotency_key'] + ':' + output['output_id'],
                evidence=[dict(ref='readback.json', sha256='c' * 64)], issues=[],
                checks=dict(readback='passed', frontend='passed', media='passed'))])

    def check(self):
        return policy.validate_result(self.result, self.request)

    def rejects(self, code):
        with self.assertRaises(policy.Blocked) as raised:
            self.check()
        self.assertEqual(raised.exception.item['code'], code)

    def test_correlated_verified_result(self):
        self.assertEqual(self.check()['status'], 'succeeded')

    def test_missing_output(self):
        self.request['outputs'].append(dict(self.request['outputs'][0], output_id='second'))
        self.rejects('output_coverage')

    def test_duplicate_result(self):
        self.result['outputs'] *= 2
        self.rejects('duplicate_output')

    def test_source_correlation(self):
        self.result['source']['run_id'] = 'another-run'
        self.rejects('correlation_mismatch')

    def test_wrong_key(self):
        self.result['outputs'][0]['idempotency_key'] = 'wrong'
        self.rejects('idempotency_mismatch')

    def test_unverified_frontend(self):
        self.result['outputs'][0]['checks']['frontend'] = 'not_applicable'
        self.rejects('frontend_required')

    def test_requested_media_must_be_verified(self):
        self.result['outputs'][0]['checks']['media'] = 'not_applicable'
        self.rejects('media_required')

    def test_draft_is_not_publication(self):
        self.request['outputs'][0]['publication_mode'] = 'draft'
        self.rejects('state_mismatch')
        self.result['outputs'][0]['actual_state'] = 'draft'
        self.result['outputs'][0]['checks']['frontend'] = 'not_applicable'
        self.assertEqual(self.check()['status'], 'succeeded')

    def test_update_cannot_name_another_entity(self):
        self.request['outputs'][0].update(operation='update', target_id='101')
        self.rejects('target_mismatch')

    def test_uncertain_write_requires_reconciliation(self):
        self.result.update(status='partial', retry='after_input')
        self.result['outputs'][0].update(status='partial', write_state='uncertain')
        self.rejects('reconciliation_required')
        self.result['retry'] = 'reconcile_first'
        self.assertEqual(self.check()['status'], 'partial')

    def test_write_cannot_be_reported_as_blocked(self):
        self.result.update(status='blocked', retry='after_input',
                           issues=[dict(code='write_error', path='', message='Reconcile')])
        self.result['outputs'][0]['status'] = 'partial'
        self.rejects('partial_required')

    def test_rejected_intake_may_omit_request_context_and_policy(self):
        result = dict(schema_version='1.0', request_id='rejected', source=dict(kind='interactive'),
                      status='needs_input', outputs=[], knowledge=[], issues=[],
                      questions=['Which site?'], retry='after_input')
        self.assertEqual(policy.validate_result(result)['status'], 'needs_input')
        result['source'] = copy.deepcopy(self.request['source'])
        with self.assertRaises(policy.Blocked) as raised:
            policy.validate_result(result)
        self.assertEqual(raised.exception.item['code'], 'unattended_questions')


if __name__ == '__main__':
    unittest.main()
