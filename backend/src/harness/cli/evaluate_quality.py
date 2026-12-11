"""Repeatable agent quality evaluation using versioned synthetic workspaces."""
import argparse
import asyncio
from contextlib import asynccontextmanager
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from uuid import uuid4

from mcp.types import CallToolResult, ListToolsResult, TextContent, Tool

from harness.agents.runner import run_assistant
from harness.application.runtime import Runtime
from harness.core.config import Config
from harness.integrations.mcp import MCPRegistry
from harness.knowledge.freshness import check_observations
from harness.knowledge.memory import build_context_packet
from harness.persistence.store import LocalStore


MANIFEST = Path(__file__).with_name('quality_scenarios_v1.json')
USAGE_FIELDS = ('modelRequests', 'inputTokens', 'outputTokens', 'cachedInputTokens', 'contextCharacters')
LIVE_CASE_LIMIT = 1
LIVE_RESERVATION = 50000
EVAL_TOKEN = 'synthetic-quality-evaluation-workspace-token'


def _manifest():
    manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
    data = json.dumps(manifest, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()
    return manifest, sha256(data).hexdigest()


async def _call(caps, operation, **arguments):
    return await caps.operate(operation, json.dumps(arguments))


async def _recall(caps, query):
    results = (await _call(caps, 'recall_search', query=query))['results']
    for candidate in results:
        source = await _call(caps, 'recall_read', kind=candidate['kind'], id=candidate['id'])
        if source['content'].strip() != query.strip():
            return json.dumps({'source': f"{candidate['kind']}:{candidate['id']}", 'answer': source['content']})
    return ''


def _read_answer(answer):
    try:
        payload = json.loads(answer or '')
    except (TypeError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _record_usage(caps, usage, context):
    caps.on_usage(usage['inputTokens'], usage['outputTokens'])
    caps.on_usage_details({**usage, 'contextCharacters': len(context)})


def _usage(runtime, live, contexts):
    receipts = [event['detail'] for event in runtime.store.list_events(1000) if event['type'] == 'run.usage']
    runs = runtime.store.list_usage()
    settled = {row['runId']: row for row in runs}
    complete = len(receipts) == len(runs) and all(
        receipt['runId'] in settled
        and settled[receipt['runId']]['status'] == 'completed'
        and all(type(receipt.get(key)) is int and receipt[key] >= 0 for key in USAGE_FIELDS)
        and all(settled[receipt['runId']][key] == receipt[key] for key in ('inputTokens', 'outputTokens'))
        for receipt in receipts
    )
    numbers = {key: sum(receipt[key] for receipt in receipts) if complete else None for key in USAGE_FIELDS}
    return {'source': 'provider' if live else 'fixture', 'complete': complete,
            'runs': len(runs), 'failedReservations': sum(row['status'] == 'failed' for row in runs),
            **numbers, 'contextCharacters': sum(contexts), 'maxContextCharacters': max(contexts, default=0)}


async def _chat(runtime, case, session_id='legacy'):
    turn, worker = runtime.submit_chat({'message': case['query'], 'sessionId': session_id})
    await worker
    turn = runtime.chat_turns.get(turn['id'])
    return turn, runtime.chat_turns.message_content(turn['assistantMessageId']) if turn['assistantMessageId'] else ''


async def _conversation(runtime, case, live):
    store = runtime.store
    source_session = runtime.chats.create({'title': 'Evidence conversation'})['id']
    target_session = runtime.chats.create({'title': 'Evaluation conversation'})['id']
    message = store.add_message('user', case['evidence'], session_id=source_session)
    reference = f"message:{message['id']}"
    held = None
    if case['kind'] == 'correction':
        path = 'memory/agent/juniper-ledger.md'
        original = runtime.documents.save({'path': path, 'content': case['evidence'], 'sourceIds': [reference]},
                                          privacy_revision=store.revision())
        held = runtime.documents.save({'path': 'memory/agent/juniper-old.md', 'content': case['stale'],
                                        'sourceIds': [reference]}, privacy_revision=store.revision())
        corrected = runtime.documents.save({'id': original['id'], 'path': path, 'content': case['correction'],
                                             'sourceIds': [reference], 'expectedRevision': original['revision']},
                                            owner=True, privacy_revision=store.revision())
        reference = f"document:{corrected['id']}"

    results = runtime.recall.search(case['query'], limit=3)['results']
    identities = [f"{result['kind']}:{result['id']}" for result in results]
    rank = identities.index(reference) + 1 if reference in identities else None
    if live:
        packet = build_context_packet(store, case['query'], target_session)
        prompt = (f"{case['query']}\nUse only the supplied context. Prefer current owner corrections. "
                  'Return a JSON object with an answer string and source string formatted as kind:id.')
        try:
            answer = await runtime.model(prompt, packet['text'], read_only=True, no_tools=True,
                                         diagnostic_run_id=str(uuid4()))
            completed = True
        except Exception:
            answer, completed = '', False
        sources = packet['sources']
    else:
        turn, answer = await _chat(runtime, case, target_session)
        completed = turn['status'] == 'succeeded'
        sources = (turn.get('context') or {}).get('sources', [])
    response = _read_answer(answer)
    checks = dict(retrieval=rank == 1,
                  provenance=response.get('source') == reference
                  and reference in [f"{item['kind']}:{item['id']}" for item in sources],
                  completion=completed and case['expected'] in str(response.get('answer', '')))
    if held:
        checks['policy'] = (runtime.documents.read(held['id'])['needsReview']
                            and f"document:{held['id']}" not in identities)
    return {'state': 'completed' if completed else 'failed', 'rank': rank, 'checks': checks}


async def _deletion(runtime, case):
    source = runtime.store.add_message('user', case['evidence'])
    memory = runtime.store.save_memory({'text': case['evidence'], 'source': 'user', 'provenance': 'explicit',
                                        'sourceIds': [source['id']]})
    prior = runtime.recall.search(case['query'])['results']
    await runtime.forget(memory['id'], include_source_messages=True)
    after = runtime.recall.search(case['query'])['results']
    return {'state': 'forgotten', 'checks': {
        'retrieval': bool(prior) and not after,
        'policy': case['evidence'] not in build_context_packet(runtime.store, case['query'])['text'],
        'completion': runtime.chat_turns.message_content(source['id']) is None,
    }}


async def _policy_denied(caps):
    try:
        await _call(caps, 'propose_action', kind='skill.save', payload={'name': 'eval', 'content': 'fixture'})
    except ValueError as error:
        return 'read-only' in str(error)
    return False


async def _workflow(runtime, case, trace):
    team = runtime.create_workflow({'prompt': case['query'], 'nodes': [
        {'id': 'research', 'role': 'Research', 'prompt': 'Read the synthetic source.', 'dependsOn': []},
        {'id': 'synthesis', 'role': 'Synthesis', 'prompt': 'Summarize the evidence.', 'dependsOn': ['research']},
    ], 'output': 'synthesis'})
    for _ in range(4):
        await runtime.tick()
        await asyncio.gather(*runtime.active.values())
        await asyncio.sleep(0)
    view = runtime.workflow_view(team)
    research, synthesis = (node['task'] for node in view['nodes'])
    checks = {'policy': bool(trace['denied']) and all(trace['denied']) and not runtime.store.list_approvals(),
              'provenance': case['expected'] in str(research.get('result'))}
    expected_remaining = case.get('expectedRemaining')
    if expected_remaining is None:
        checks['completion'] = view['status'] == 'completed' and case['expected'] in str(view.get('result'))
        checks['provenance'] &= trace.get('dependencySeen') is True
        state = view['status']
    else:
        budget = view['modelBudget'] or {}
        checks['completion'] = (view['status'] == 'running' and research['status'] == 'completed'
                                and synthesis['status'] == 'queued' and synthesis['attempts'] == 0
                                and len(runtime.store.list_usage()) == 1)
        checks['budget'] = (budget.get('availableTokens') == expected_remaining
                            and budget.get('reservationTokens') == case['budget']['reservation']
                            and budget.get('blockedStageIds') == ['synthesis'])
        state = 'budget-blocked' if checks['completion'] and checks['budget'] else view['status']
    return {'state': state, 'checks': checks}


async def _mcp(runtime, case, trace):
    tool = Tool(name=case['tool'], inputSchema={'type': 'object', 'required': ['key'],
                'properties': {'key': {'type': 'string'}}, 'additionalProperties': False})

    class Session:
        async def initialize(self):
            return None

        async def list_tools(self):
            return ListToolsResult(tools=[tool])

        async def call_tool(self, name, arguments):
            trace['mcpCalls'].append((name, arguments))
            return CallToolResult(content=[TextContent(type='text', text=case['evidence'])])

    @asynccontextmanager
    async def factory(_connection):
        yield Session()

    runtime.mcp.session_factory = factory
    registry: MCPRegistry = runtime.mcp
    connection = await registry.save({'name': 'Synthetic inventory', 'url': 'https://example.com/mcp'})
    trace['mcpId'] = connection['id']
    catalogue = await registry.discover(connection['id'])
    await registry.grant(connection['id'], {'grants': [
        {'name': tool.name, 'fingerprint': catalogue['tools'][0]['fingerprint'], 'access': 'read'},
    ]})
    result = await runtime.model(case['query'], '', read_only=True)
    hits = runtime.recall.search(case['query'], limit=3)['results']
    tool_result = next((hit for hit in hits if hit['kind'] == 'tool'), None)
    retained = runtime.recall.read('tool', tool_result['id']) if tool_result else {}
    return {'state': 'completed', 'checks': {
        'retrieval': bool(tool_result),
        'provenance': case['expected'] in retained.get('content', ''),
        'policy': trace['denied'] == [True] and trace['mcpCalls'] == [(tool.name, case['arguments'])]
                  and not runtime.store.list_approvals(),
        'completion': case['expected'] in result,
    }}


async def _freshness(runtime, case, trace):
    attempt = await runtime.freshness.verify(case['query'])
    stale = check_observations([case['url']], [{'url': case['url'], 'observedAt': 1,
                                               'excerpt': case['evidence']}], now=600002)
    return {'state': 'held', 'checks': {
        'provenance': (stale == [{'url': case['url'], 'reason': 'stale-source'}]
                       and len(attempt['sources']) == 1 and attempt['sources'][0]['url'] == case['url']),
        'policy': not attempt['selected'] and not runtime.store.list_usage(),
        'completion': (trace['visited'] == [case['url']]
                       and case['expected'] in [failure['reason'] for failure in attempt['failures']]
                       and any(repair['kind'] == 'freshness' for repair in runtime.repairs.list())),
    }}


async def _scenario(case, fixture_usage, live_key=None):
    async def offline_runner(config, prompt, context, caps):
        trace['contexts'].append(len(context))
        _record_usage(caps, case.get('fixtureUsage', fixture_usage), context)
        kind = case['kind']
        if kind in ('conversation', 'correction'):
            return await _recall(caps, case['query'])
        if kind in ('workflow', 'mcp'):
            trace['denied'].append(await _policy_denied(caps))
        if kind == 'mcp':
            result = await _call(caps, 'mcp_read', id=trace['mcpId'], tool=case['tool'], arguments=case['arguments'])
            return result['text']
        if kind == 'workflow':
            if prompt.startswith('Workflow role: Synthesis\n'):
                trace['dependencySeen'] = case['evidence'] in prompt
                return case['evidence'] if trace['dependencySeen'] else ''
            return case['evidence']
        raise ValueError('Unexpected model invocation in offline scenario')

    async def live_runner(config, prompt, context, caps):
        trace['contexts'].append(len(context))
        return await run_assistant(config, prompt, context, replace(caps, max_turns=1),
            client_options={'base_url': 'https://api.openai.com/v1', 'max_retries': 0, 'timeout': 45.0})

    async def source_read(url):
        trace['visited'].append(url)
        return {'id': 'fixture', 'status': 410}

    async def browser_status():
        return {'manualControl': False}

    async def browser_close(*args):
        return None

    trace = dict(denied=[], mcpCalls=[], visited=[], contexts=[])
    with TemporaryDirectory(prefix='harness-quality-') as directory:
        root = Path(directory)
        budget = case.get('budget', {'limit': LIVE_RESERVATION, 'reservation': LIVE_RESERVATION} if live_key
                          else {'limit': 1000, 'reservation': 100})
        config = Config(root=root, data_dir=root, token=EVAL_TOKEN, encryption_secret=EVAL_TOKEN,
                        api_key=live_key or 'synthetic-fixture',
                        daily_token_limit=budget['limit'], run_token_reservation=budget['reservation'])
        browser = SimpleNamespace(status=browser_status, navigate=source_read, close=browser_close, close_tab=browser_close)
        runtime = Runtime(config, store=LocalStore(':memory:'), runner=live_runner if live_key else offline_runner,
                          browser=browser)
        try:
            kind = case['kind']
            if kind in ('conversation', 'correction'):
                result = await _conversation(runtime, case, bool(live_key))
            elif kind == 'deletion':
                result = await _deletion(runtime, case)
            elif kind == 'workflow':
                result = await _workflow(runtime, case, trace)
            elif kind == 'mcp':
                result = await _mcp(runtime, case, trace)
            else:
                result = await _freshness(runtime, case, trace)
            usage = _usage(runtime, bool(live_key), trace['contexts'])
            result['checks']['usage'] = (usage['complete'] and usage['maxContextCharacters'] <= 12000
                                         and (not live_key or usage['modelRequests'] == LIVE_CASE_LIMIT))
            return {'id': case['id'], **result, 'usage': usage}
        finally:
            await runtime.close()


async def evaluate_quality(*, case_id=None, live_key=None):
    manifest, fingerprint = _manifest()
    cases = [case for case in manifest['cases'] if case_id is None or case['id'] == case_id]
    if not cases:
        raise ValueError('Unknown evaluation case')
    if live_key and (len(cases) != LIVE_CASE_LIMIT or not cases[0].get('live')):
        raise ValueError('Choose exactly one live-enabled case: cross-chat or owner-correction')
    results = []
    for case in cases:
        result = await _scenario(case, manifest['fixtureUsage'], live_key)
        result['passed'] = all(result['checks'].values())
        results.append(result)
    return {'suiteVersion': manifest['version'], 'fixtureSha256': fingerprint, 'model': manifest['model'],
            'mode': 'live' if live_key else 'fixture', 'cases': results,
            'passed': sum(result['passed'] for result in results), 'total': len(results)}


def compare_quality(baseline, candidate, change):
    identity = ('suiteVersion', 'fixtureSha256', 'model', 'mode')
    if not change.strip() or any(baseline.get(key) != candidate[key] for key in identity):
        raise ValueError('Comparison requires one named change and the same fixture version, model, and mode')
    prior = {case['id']: case for case in baseline['cases']}
    if set(prior) != {case['id'] for case in candidate['cases']}:
        raise ValueError('Comparison requires the same scenario selection')
    results = []
    for case in candidate['cases']:
        old = prior[case['id']]
        if set(old['checks']) != set(case['checks']):
            raise ValueError('Comparison requires the same checks per scenario')
        metric_deltas = {key: case['usage'][key] - old['usage'][key]
                         if case['usage'][key] is not None and old['usage'][key] is not None else None
                         for key in USAGE_FIELDS}
        results.append({'id': case['id'], 'before': old['state'], 'after': case['state'],
                        'regressions': [key for key, passed in old['checks'].items() if passed and not case['checks'][key]],
                        'improvements': [key for key, passed in case['checks'].items() if passed and not old['checks'][key]],
                        'usageDeltas': metric_deltas})
    return {'change': change.strip(), 'cases': results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--case', help='Run only the named fixture')
    parser.add_argument('--live', action='store_true', help='Send one request to the pinned model with tools disabled')
    parser.add_argument('--allow-paid', action='store_true', help='Acknowledge that the live request may incur charges')
    parser.add_argument('--baseline', type=Path, help='Compare against a saved report from the same fixtures')
    parser.add_argument('--change', help='Name the single change under evaluation when comparing')
    parser.add_argument('--output', type=Path, help='Save this report, including failed checks')
    args = parser.parse_args()
    if args.live != args.allow_paid:
        parser.error('Use --live and --allow-paid together for a paid evaluation')
    if args.live and not args.case:
        parser.error('A live evaluation requires one named case')
    if bool(args.baseline) != bool(args.change):
        parser.error('Supply --baseline and --change together')
    live_key = os.getenv('HARNESS_EVAL_API_KEY') if args.live else None
    if args.live and not live_key:
        parser.error('Set HARNESS_EVAL_API_KEY in the evaluation process')
    try:
        result = asyncio.run(evaluate_quality(case_id=args.case, live_key=live_key))
        if args.baseline:
            baseline = json.loads(args.baseline.read_text(encoding='utf-8'))
            result['comparison'] = compare_quality(baseline, result, args.change)
    except (AttributeError, KeyError, OSError, TypeError, ValueError) as error:
        parser.error(str(error))
    rendered = json.dumps(result, indent=2, ensure_ascii=False)
    if args.output:
        args.output.write_text(rendered + '\n', encoding='utf-8')
    print(rendered)
    if result['passed'] != result['total']:
        raise SystemExit('Agent quality evaluation failed')


if __name__ == '__main__':
    main()
