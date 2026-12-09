import json
import os
import tempfile
import unittest
import time
from unittest.mock import patch
from pathlib import Path

from harness.persistence.store import LocalStore, canonical_json


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.path = str(Path(self.tmp.name) / 'assistant.sqlite')
        self.store = LocalStore(self.path)

    def test_initialization_failure_closes_database_handle(self):
        import sqlite3
        from unittest.mock import MagicMock
        connection = MagicMock()
        connection.executescript.side_effect = sqlite3.OperationalError('synthetic initialization failure')
        with patch('harness.persistence.store.sqlite3.connect', return_value=connection):
            with self.assertRaisesRegex(sqlite3.OperationalError, 'synthetic initialization failure'):
                LocalStore(':memory:')
        connection.close.assert_called_once()

    def test_daily_usage_totals_include_all_runs_and_reservations(self):
        for i in range(105):
            self.store.reserve_usage(f'completed-{i}',100000,100)
            self.store.finish_usage(f'completed-{i}',3,2)
        self.store.reserve_usage('pending-budget',100000,100)
        self.store.reserve_usage('unknown-outcome',100000,100)
        self.store.fail_usage('unknown-outcome')
        summary=self.store.usage_summary()
        self.assertEqual(summary['chargedTokens'],725)
        self.assertEqual(summary['reservedTokens'],100)
        self.assertEqual(summary['inputTokens'],315)
        self.assertEqual(summary['outputTokens'],210)
        self.assertEqual(summary['failedTokens'],100)

    def tearDown(self):
        self.store.close()
        for attempt in range(8):
            try: self.tmp.cleanup(); break
            except PermissionError:
                if attempt == 7: raise
                time.sleep(0.05 * (attempt + 1))

    def test_live_runtime_ownership_is_exclusive_and_clean_close_releases_it(self):
        second = LocalStore(self.path)
        try:
            self.store.claim_runtime_ownership()
            with self.assertRaisesRegex(RuntimeError, 'Another local assistant owns'):
                second.claim_runtime_ownership()
            self.store.close()
            second.claim_runtime_ownership()
        finally: second.close()

    def test_schema_reopens_and_keeps_camel_case_records(self):
        task = self.store.create_task({'prompt': 'persist this'})
        self.store.close()
        self.store = LocalStore(self.path)
        got = self.store.get_task(task['id'])
        self.assertEqual(got['prompt'], 'persist this')
        self.assertIn('createdAt', got)
        cols = {r['name'] for r in self.store._rows('PRAGMA table_info(tasks)')}
        self.assertIn('created_at', cols)

    def test_task_transitions_and_recovery(self):
        task = self.store.create_task({'prompt': 'work'})
        running = self.store.update_task(task['id'], {'status': 'running'})
        self.assertEqual(running['attempts'], 1)
        with self.assertRaisesRegex(ValueError, 'Illegal task transition'):
            self.store.update_task(task['id'], {'status': 'queued'})
        recovered = self.store.recover_interrupted()
        self.assertEqual(recovered['requeued'], 1)
        self.assertEqual(self.store.get_task(task['id'])['status'], 'queued')

    def test_recovery_distinguishes_undelivered_dispatched_and_legacy_claims(self):
        task = self.store.create_task({'prompt': 'Resume after interrupted preflight'})
        self.store.update_task(task['id'], {'status': 'running'})
        self.store.update_task(task['id'], {'status': 'waiting_approval'})
        approvals = {}
        for stage in ('preflight', 'dispatched', 'legacy'):
            approval = self.store.create_approval({'kind': 'skill.save', 'payload': {}, 'summary': stage,
                                                   'taskId': task['id'] if stage == 'preflight' else None})
            self.store.decide_approval(approval['id'], 'approved', approval['digest'])
            claimed = self.store.claim_execution(approval['id'], preflight=stage != 'legacy')
            if stage == 'dispatched':
                self.store.record_action_dispatch(claimed)
            approvals[stage] = approval['id']

        self.store.close()
        self.store = LocalStore(self.path)
        recovered = self.store.recover_interrupted()
        self.assertEqual(recovered['preflightRejected'], 1)
        self.assertEqual(recovered['uncertain'], 2)
        stopped = self.store.get_approval(approvals['preflight'])
        self.assertEqual((stopped['status'], stopped['result']), ('failed', {'delivery': 'not_dispatched'}))
        self.assertEqual(self.store.get_task(task['id'])['status'], 'queued')
        for stage in ('dispatched', 'legacy'):
            self.assertEqual(self.store.get_approval(approvals[stage])['status'], 'uncertain')
        for approval_id in approvals.values():
            with self.assertRaisesRegex(ValueError, 'already claimed'):
                self.store.claim_execution(approval_id)

    def test_queued_iterator_spans_batches_while_tasks_leave_the_queue(self):
        with patch('harness.persistence.store._now', return_value=1000):
            tasks = [self.store.create_task({'prompt': f'Queued {index}'}) for index in range(205)]
        seen = []
        for task in self.store.iter_queued_tasks():
            seen.append(task['id'])
            self.store.update_task(task['id'], {'status': 'running'})
            self.store.update_task(task['id'], {'status': 'completed', 'result': 'Done'})
        self.assertEqual(seen, [task['id'] for task in tasks])
        self.assertEqual(list(self.store.iter_queued_tasks()), [])

    def test_memory_revision_lineage_and_explicit_protection(self):
        m = self.store.save_memory({'text':'Prefers tea','source':'message:m1','provenance':'explicit'})
        updated = self.store.update_memory(m['id'], {'text':'Prefers green tea'})
        self.assertEqual(updated['sourceIds'], ['message:m1'])
        self.assertEqual(len(self.store.memory_lineage(m['id'])), 2)
        with self.assertRaisesRegex(ValueError, 'Inference cannot replace explicit'):
            self.store.update_memory(m['id'], {'provenance':'inferred'})
        self.assertEqual(self.store.revision(), 2)

    def test_approval_digest_and_exactly_once_claim(self):
        a = self.store.create_approval({'kind':'write','payload':{'z':1,'a':'✓'},'summary':'Write item'})
        self.assertEqual(len(a['digest']), 64)
        self.store.decide_approval(a['id'], 'approved', a['digest'])
        self.assertEqual(self.store.claim_execution(a['id'])['status'], 'executing')
        with self.assertRaisesRegex(ValueError, 'already claimed'):
            self.store.claim_execution(a['id'])

    def test_forget_redacts_managed_copies_and_removes_known_source(self):
        message = self.store.add_message('user', 'I prefer oolong tea')
        memory = self.store.save_memory({'text':'oolong tea','source':'message:'+message['id'],'provenance':'explicit'})
        task = self.store.create_task({'prompt':'remember oolong tea'})
        result = self.store.forget_memory(memory['id'], True)
        self.assertFalse(result['rawHistoryRetained'])
        self.assertEqual(self.store.list_memories(), [])
        self.assertEqual(self.store.get_task(task['id'])['prompt'], 'remember [forgotten]')
        self.assertEqual(self.store.list_messages(), [])

    def test_memory_patch_validation_and_nested_savepoint(self):
        memory = self.store.save_memory({'text':'likes tea','source':'chat','provenance':'inferred'})
        for patch in ({'text':' '}, {'kind':'unknown'}, {'confidence':2}, {'sourceIds':[]}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                self.store.update_memory(memory['id'], patch)
        def outer():
            try:
                self.store._tx(lambda: (self.store.db.execute("INSERT INTO settings VALUES ('temporary','null')"), (_ for _ in ()).throw(ValueError('rollback inner'))))
            except ValueError:
                pass
            self.store.db.execute("INSERT INTO settings VALUES ('survives','true')")
        self.store._tx(outer)
        self.assertIsNone(self.store.get_setting('temporary'))
        self.assertTrue(self.store.get_setting('survives'))

    def test_js_canonical_json_numbers_and_idempotent_close(self):
        self.assertEqual(canonical_json({'a': 1.0, 'b': -0.0, 'c': 1e-6, 'd': 1e21}),
                         '{"a":1,"b":0,"c":0.000001,"d":1e+21}')
        self.store.close()
        self.store.close()

    def test_goal_step_validation_and_forget_redaction(self):
        with self.assertRaisesRegex(ValueError, 'Invalid task kind'):
            self.store.create_task({'prompt':'bad kind','kind':'other'})
        goal = self.store.create_goal({'title':'trip','steps':[{'id':'s1','title':'Visit Kyoto','status':'pending','result':'Visit Kyoto'}]})
        with self.assertRaisesRegex(ValueError, 'Invalid goal status'):
            self.store.update_goal(goal['id'], {'status':'unknown'})
        memory = self.store.save_memory({'text':'Kyoto','source':'note','provenance':'explicit'})
        self.store.forget_memory(memory['id'])
        step = self.store.list_goals()[0]['steps'][0]
        self.assertEqual(step['title'], 'Visit [forgotten]')
        self.assertEqual(step['result'], 'Visit [forgotten]')


if __name__ == '__main__':
    unittest.main()
