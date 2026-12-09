import asyncio
from datetime import date, datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zoneinfo import ZoneInfo

from harness.application.runtime import Runtime
from harness.core.config import Config
from harness.scheduling.nightly_dreams import local_instant, surrounding_occurrence
from tests.offline_loop import OfflineAsyncCase


def stamp(iso):
    return int(datetime.fromisoformat(iso).timestamp() * 1000)


class DreamClockTests(TestCase):
    def test_toronto_spring_and_fall_keep_three_am_local(self):
        zone = ZoneInfo('America/Toronto')
        self.assertEqual(local_instant(date(2026, 3, 7), zone), stamp('2026-03-07T08:00:00+00:00'))
        self.assertEqual(local_instant(date(2026, 3, 8), zone), stamp('2026-03-08T07:00:00+00:00'))
        self.assertEqual(local_instant(date(2026, 11, 1), zone), stamp('2026-11-01T08:00:00+00:00'))

    def test_gap_uses_first_valid_local_minute_and_fold_uses_first_instant(self):
        zone = ZoneInfo('Europe/Helsinki')
        gap = local_instant(date(2026, 3, 29), zone)
        self.assertEqual(datetime.fromtimestamp(gap / 1000, zone).hour, 4)
        self.assertEqual(local_instant(date(2026, 10, 25), zone), stamp('2026-10-25T00:00:00+00:00'))
        _, next_ = surrounding_occurrence(stamp('2026-10-25T00:10:00+00:00'), zone, future=True)
        self.assertEqual(next_, stamp('2026-10-26T01:00:00+00:00'))

    def test_tokyo_is_independent_of_host_zone(self):
        zone = ZoneInfo('Asia/Tokyo')
        self.assertEqual(local_instant(date(2026, 3, 8), zone), stamp('2026-03-07T18:00:00+00:00'))


class NightlyDreamTests(OfflineAsyncCase):
    async def asyncSetUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        self.config = Config(root=root, data_dir=root / '.assistant', token='local-dream-test-credential',
                             api_key='synthetic-test', encryption_secret='nightly-dream-test-encryption',
                             daily_token_limit=10000, run_token_reservation=100)
        self.calls = []
        self.runtime = self.new_runtime()
        self.before = stamp('2026-03-07T12:00:00+00:00')
        self.due = stamp('2026-03-08T07:00:00+00:00')

    async def asyncTearDown(self):
        await self.runtime.close()

    def new_runtime(self):
        return Runtime(self.config, runner=self.synthetic_runner)

    async def synthetic_runner(self, config, prompt, context, caps):
        self.assertTrue(caps.read_only)
        self.assertFalse(caps.web_search)
        self.assertIsNone(caps.operate)
        with self.assertRaisesRegex(ValueError, 'read-only'):
            await caps.remember('reflection is not curated memory')
        with self.assertRaisesRegex(ValueError, 'read-only'):
            await caps.schedule('No follow-up should be scheduled', '2026-04-01T00:00:00Z')
        self.calls.append(context)
        caps.on_usage(7, 3)
        return json.dumps(dict(facts='Synthetic reflection on the retained sources.', inferences='Possibly recurring work.',
                               lessons='Keep durable records.', followUp='Review a draft with the owner.'))

    def configure(self, **options):
        return self.runtime.nightly_dreams.configure(dict(timezone='America/Toronto', **options), now=self.before)

    async def tick(self, moment):
        await self.runtime.tick(now=moment)
        if self.runtime.active:
            await asyncio.gather(*self.runtime.active.values())
        await asyncio.sleep(0)

    def seed(self):
        return self.runtime.store.add_message('user', 'Planned a release checklist.')

    def receipts(self):
        return [item for item in self.runtime.nightly_dreams.notifications() if item['title'] == 'Nightly dream ready']

    async def test_repeated_ticks_and_travel_do_not_replay_a_completed_date(self):
        self.configure()
        source = self.seed()
        pending = self.runtime.store.append_event('action.started', {'kind': 'gmail.send'})
        completed = self.runtime.store.append_event('action.completed', {'kind': 'calendar.create', 'result': {'id': 'retained'}})
        tool = self.runtime.store.append_event('mcp.result', {'result': 'Synthetic MCP result'})
        await self.tick(self.due - 1)
        self.assertEqual(self.calls, [])
        await asyncio.gather(self.tick(self.due), self.tick(self.due))
        self.assertEqual(len(self.calls), 1)
        for reference in (f"message:{source['id']}", f"event:{completed['id']}", f"event:{tool['id']}"):
            self.assertIn(reference, self.calls[0])
        self.assertNotIn(pending['id'], self.calls[0])
        receipt, = self.receipts()
        document = self.runtime.documents.read(receipt['dreamDocumentId'])
        self.assertEqual(document['path'], 'memory/dreams/2026-03-08.md')
        self.assertEqual(document['provenance'], 'inferred')
        self.assertFalse(self.runtime.store.list_memories())
        settings = self.runtime.nightly_dreams.configure({'timezone': 'America/Los_Angeles'}, now=self.due)
        self.assertEqual(settings['nextNightlyDreamAt'], stamp('2026-03-09T10:00:00+00:00'))
        actual = self.runtime.nightly_dreams.configure({'browserTimezone': 'Asia/Tokyo'}, now=self.due)
        self.assertEqual(actual['timezone'], 'America/Los_Angeles')
        await self.tick(stamp('2026-03-08T11:00:00+00:00'))
        self.assertEqual(len(self.receipts()), 1)

    async def test_downtime_coalesces_to_latest_date_with_restart_projection_recovery(self):
        self.configure()
        self.seed()
        later = stamp('2026-03-12T09:00:00+00:00')
        with patch.object(self.runtime.workspace, 'write', side_effect=OSError('offline projection')):
            await self.tick(later)
        receipt, = self.receipts()
        document_id = receipt['dreamDocumentId']
        document = self.runtime.documents.read(document_id)
        self.assertEqual(document['path'], 'memory/dreams/2026-03-12.md')
        self.assertTrue(self.runtime.store.get_setting('memoryProjectionStale'))
        await self.runtime.close()
        self.runtime = self.new_runtime()
        with patch('harness.application.runtime.now_ms', return_value=later):
            await self.runtime.start()
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(self.receipts()), 1)
        self.assertEqual(self.receipts()[0]['dreamDocumentId'], document_id)
        file = await self.runtime.workspace.read(document['path'])
        self.assertIn('Synthetic reflection on the retained sources.', file['content'])

    async def test_budget_failure_is_visible_and_explicit_retry_is_bounded(self):
        self.configure()
        self.seed()
        self.config.daily_token_limit = 1
        await self.tick(self.due)
        task_id = 'nightly-dream-2026-03-08'
        self.assertIn('budget', self.runtime.store.get_task(task_id)['error'].lower())
        for _ in range(2):
            self.runtime.retry_task(task_id)
            await self.tick(self.due)
        with self.assertRaisesRegex(ValueError, 'retry limit'):
            self.runtime.retry_task(task_id)
        self.assertFalse(self.receipts())
        self.assertEqual(self.calls, [])

    async def test_correction_and_forgetting_prevent_late_or_retained_copies(self):
        self.configure()
        source = self.seed()
        memory = self.runtime.store.save_memory(dict(text='Release checklist', provenance='explicit',
            source='user', sourceIds=[source['id']]))
        original_runner = self.runtime.runner

        async def concurrent_correction(*args):
            reply = await original_runner(*args)
            self.runtime.store.update_memory(memory['id'], dict(text='Release procedure', provenance='explicit',
                source='user', expectedRevision=self.runtime.store.revision()))
            return reply

        self.runtime.runner = concurrent_correction
        await self.tick(self.due)
        self.assertFalse(self.receipts())
        self.assertIn('revision changed', self.runtime.store.get_task('nightly-dream-2026-03-08')['error'])
        self.runtime.runner = original_runner
        self.runtime.retry_task('nightly-dream-2026-03-08')
        await self.tick(self.due)
        receipt, = self.receipts()
        dream_path = self.runtime.documents.read(receipt['dreamDocumentId'])['path']
        await self.runtime.forget(memory['id'])
        self.assertNotIn('dreamDocumentId', self.receipts()[0])
        with self.assertRaisesRegex(ValueError, 'not found'):
            self.runtime.documents.read(receipt['dreamDocumentId'])
        self.assertFalse((self.runtime.workspace.root / dream_path).exists())
        self.assertFalse(any(result['title'] == dream_path for result in self.runtime.recall.search('reflection')['results']))

    async def test_owner_document_revision_invalidates_known_dream_copies(self):
        self.configure()
        message = self.seed()
        body = dict(path='memory/agent/release.md', content='Owner confirmed the old release plan.',
                    sourceIds=[f"message:{message['id']}"])
        source = self.runtime.documents.save(body, owner=True, privacy_revision=self.runtime.store.revision())
        await self.tick(self.due)
        receipt, = self.receipts()
        dream = self.runtime.documents.read(receipt['dreamDocumentId'])
        self.assertIn(f"document:{source['id']}", dream['sourceIds'])
        self.assertIn('Owner confirmed the old release plan.', self.calls[0])
        self.runtime.documents.save({**body, 'id': source['id'], 'expectedRevision': source['revision'],
                                     'content': 'Owner confirmed the corrected release plan.'},
                                    owner=True, privacy_revision=self.runtime.store.revision())
        await self.runtime.project_memory()
        self.assertNotIn('dreamDocumentId', self.receipts()[0])
        self.assertFalse((self.runtime.workspace.root / dream['path']).exists())

    async def test_unconfigured_or_disabled_model_does_not_report_written_dream(self):
        self.configure()
        self.seed()
        self.config.api_key = ''
        await self.tick(self.due)
        task_id = 'nightly-dream-2026-03-08'
        self.assertIn('Configure OPENAI_API_KEY', self.runtime.store.get_task(task_id)['error'])
        self.runtime.nightly_dreams.configure({'nightlyDreamEnabled': False}, now=self.due)
        with self.assertRaisesRegex(ValueError, 'Enable nightly dreams'):
            self.runtime.retry_task(task_id)
        self.assertIsNone(self.runtime.nightly_dreams.settings()['nextNightlyDreamAt'])
        self.assertFalse(self.receipts())

    async def test_crash_before_database_commit_requeues_once(self):
        self.configure()
        self.seed()
        self.runtime.nightly_dreams.dispatch(self.due)
        self.runtime.store.update_task('nightly-dream-2026-03-08', {'status': 'running'})
        await self.runtime.close()
        self.runtime = self.new_runtime()
        await self.tick(self.due)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(self.receipts()), 1)
        self.assertEqual(self.runtime.store.get_task('nightly-dream-2026-03-08')['attempts'], 2)
