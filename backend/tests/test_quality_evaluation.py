import contextlib
from copy import deepcopy
from io import StringIO
import json
import sys
from unittest.mock import AsyncMock, patch

from harness.cli.evaluate_quality import compare_quality, evaluate_quality, main
from tests.offline_loop import OfflineAsyncCase


class QualityEvaluationTests(OfflineAsyncCase):
    async def test_versioned_scenarios_through_runtime_and_usage_receipts(self):
        result = await evaluate_quality()
        self.assertEqual(result, await evaluate_quality())
        self.assertEqual((result['suiteVersion'], result['mode'], result['passed'], result['total']),
                         (1, 'fixture', 7, 7))
        cases = {case['id']: case for case in result['cases']}
        self.assertEqual(set(cases), {
            'cross-chat', 'owner-correction', 'source-forgotten', 'workflow-synthesis',
            'workflow-budget-hold', 'mcp-read-policy', 'stale-source-hold',
        })
        self.assertEqual(cases['workflow-budget-hold']['state'], 'budget-blocked')
        self.assertEqual(cases['workflow-budget-hold']['usage']['modelRequests'], 1)
        self.assertEqual(cases['workflow-synthesis']['usage']['cachedInputTokens'], 24)
        self.assertEqual(cases['source-forgotten']['usage']['modelRequests'], 0)
        self.assertEqual(cases['stale-source-hold']['usage']['modelRequests'], 0)

    async def test_comparison_preserves_regressions_improvements_and_usage_deltas(self):
        baseline = await evaluate_quality(case_id='cross-chat')
        candidate = deepcopy(baseline)
        candidate['cases'][0]['checks']['provenance'] = False
        candidate['cases'][0]['usage']['contextCharacters'] -= 50
        report = compare_quality(baseline, candidate, 'Smaller context')
        self.assertEqual(report['cases'][0]['regressions'], ['provenance'])
        self.assertEqual(report['cases'][0]['usageDeltas']['contextCharacters'], -50)
        reverse = compare_quality(candidate, baseline, 'Restore source')
        self.assertEqual(reverse['cases'][0]['improvements'], ['provenance'])
        with self.assertRaisesRegex(ValueError, 'same fixture version'):
            compare_quality(baseline, candidate | {'mode': 'live'}, 'Changed mode')

    async def test_live_path_is_single_turn_and_records_returned_usage(self):
        async def adapter(config, prompt, context, caps, *, client_options):
            self.assertEqual(config.model, 'gpt-6-luna')
            self.assertFalse(config.database_path.exists())
            self.assertTrue(caps.read_only)
            self.assertIsNone(caps.operate)
            self.assertFalse(caps.web_search)
            self.assertEqual(caps.max_turns, 1)
            self.assertEqual(client_options['max_retries'], 0)
            self.assertEqual(client_options['base_url'], 'https://api.openai.com/v1')
            caps.on_usage(124, 13)
            caps.on_usage_details({'modelRequests': 1, 'inputTokens': 124, 'outputTokens': 13,
                                   'cachedInputTokens': 19, 'contextCharacters': len(context)})
            excerpts = context.split('RELEVANT RETAINED SOURCES (EXCERPTS)\n', 1)[1]
            source = json.loads(excerpts.splitlines()[0])
            return json.dumps({'source': "message:" + source['id'], 'answer': '07:40'})

        with patch('harness.cli.evaluate_quality.run_assistant', new=AsyncMock(side_effect=adapter)) as call:
            result = await evaluate_quality(case_id='cross-chat', live_key='synthetic-test-key')
            call.assert_awaited_once()
        self.assertEqual((result['mode'], result['passed']), ('live', 1))
        self.assertEqual(result['cases'][0]['usage']['source'], 'provider')
        self.assertEqual(result['cases'][0]['usage']['cachedInputTokens'], 19)

    async def test_invalid_live_selection_never_calls_adapter(self):
        with patch('harness.cli.evaluate_quality.run_assistant', new=AsyncMock()) as call:
            with self.assertRaisesRegex(ValueError, 'exactly one live-enabled case'):
                await evaluate_quality(case_id='workflow-synthesis', live_key='synthetic-test-key')
            call.assert_not_awaited()


    def test_explicit_live_consent_is_required(self):
        with patch.object(sys, 'argv', ['evaluate_quality', '--live', '--case', 'cross-chat']):
            with contextlib.redirect_stderr(StringIO()) as error, self.assertRaises(SystemExit) as reason:
                main()
        self.assertEqual(reason.exception.code, 2)
        self.assertIn('Use --live and --allow-paid together', error.getvalue())
