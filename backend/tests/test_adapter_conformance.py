import asyncio
import base64
import hashlib
import json
import subprocess
import sys
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from textwrap import dedent
from urllib.parse import parse_qs, urlparse

import httpx

from harness.api.server import create_app
from harness.application.runtime import Runtime
from harness.cli.workspace_backup import export_workspace, restore_workspace
from harness.core.config import Config
from harness.integrations.credentials import CredentialCipher
from harness.integrations.google import GoogleConnector, SCOPES
from tests.offline_loop import OfflineAsyncCase, RetryTemporaryDirectory


class AdapterConformanceTests(OfflineAsyncCase):
    async def asyncSetUp(self):
        directory = RetryTemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.config = Config(
            root=self.root, data_dir=self.root / '.assistant', serve_frontend=False,
            token='conformance-owner-authority', api_key='synthetic-model-key',
            encryption_secret='adapter-conformance-credential-key',
            google_client_id='synthetic-oauth-client', google_client_secret='synthetic-oauth-secret',
        )
        self.model_prompts = []

    async def run_model(self, config, prompt, context, capabilities):
        self.model_prompts.append(prompt)
        capabilities.on_usage(7, 3)
        return 'Synthetic task receipt'

    @asynccontextmanager
    async def service(self, config=None, *, provider=None):
        config = config or self.config
        origin = f'http://127.0.0.1:{config.port}'

        def runtime_factory(settings, store):
            store.set_setting('nightlyDreamEnabled', False)
            connector = None
            if provider is not None:
                connector = GoogleConnector(
                    settings.google_client_id, settings.google_client_secret,
                    origin + '/oauth/google/callback', settings.data_dir / 'credentials/google.enc',
                    settings.encryption_secret, transport=httpx.MockTransport(provider),
                )
            return Runtime(settings, store=store, runner=self.run_model, google=connector)

        app = create_app(config, runtime_factory)
        transport = httpx.ASGITransport(app=app)
        async with app.router.lifespan_context(app), httpx.AsyncClient(
            transport=transport, base_url=origin, trust_env=False,
        ) as client:
            yield app.state.runtime, client

    def owner(self, client):
        client.headers['Authorization'] = f'Bearer {self.config.token}'

    def json_response(self, response, status=200):
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    async def decision(self, client, approval, *, digest=None):
        return await client.post(f"/api/approvals/{approval['id']}/decision", json={
            'decision': 'approved', 'expectedDigest': digest or approval['digest'],
        })

    async def test_process_loss_recovers_work_and_preserves_dispatch_boundary(self):
        child = dedent("""
            import json
            import os
            from pathlib import Path
            import sys

            from harness.persistence.store import LocalStore

            store = LocalStore(Path(sys.argv[1]))
            store.claim_runtime_ownership()
            store.save_schedule({'id': 'conformance', 'prompt': 'Wake once', 'runAt': 1000})
            task = store.dispatch_occurrence('conformance', 1000, None)
            store.update_task(task['id'], {'status': 'running'})
            waiting = store.create_task({'prompt': 'Wait for external reconciliation'})
            store.update_task(waiting['id'], {'status': 'running'})
            store.update_task(waiting['id'], {'status': 'waiting_approval'})

            def approve(summary, task_id=None):
                approval = store.propose_approval(task_id, 'skill.save', {
                    'name': 'must-not-replay', 'content': 'Synthetic content',
                }, summary)
                store.decide_approval(approval['id'], 'approved', approval['digest'])
                return store.claim_execution(approval['id'], preflight=True)

            preflight = approve('Crash before dispatch')
            dispatched = approve('Crash after dispatch', waiting['id'])
            store.record_action_dispatch(dispatched)
            print(json.dumps([task['id'], waiting['id'], preflight, dispatched]), flush=True)
            os._exit(0)
        """)
        process = await asyncio.to_thread(
            subprocess.run, [sys.executable, '-c', child, str(self.config.database_path)],
            check=True, capture_output=True, text=True, timeout=30,
        )
        task_id, waiting_id, preflight, dispatched = json.loads(process.stdout)
        for _ in range(2):
            async with self.service() as (runtime, client):
                self.owner(client)
                await asyncio.gather(runtime.tick(), runtime.tick(), *tuple(runtime.active.values()))
                task = self.json_response(await client.get(f'/api/tasks/{task_id}'))
                self.assertEqual(task['status'], 'completed')
                self.assertEqual(task['attempts'], 2)
                self.assertEqual(task['result'], 'Synthetic task receipt')
                waiting = self.json_response(await client.get(f'/api/tasks/{waiting_id}'))
                self.assertEqual(waiting['status'], 'waiting_approval')
                page = self.json_response(await client.get('/api/tasks'))
                self.assertEqual({item['id'] for item in page['tasks']}, {task_id, waiting_id})
                schedules = self.json_response(await client.get('/api/schedules'))
                self.assertEqual([item['status'] for item in schedules['schedules']], ['completed'])

                failed = self.json_response(await client.get(f"/api/approvals/{preflight['id']}"))
                self.assertEqual(failed['status'], 'failed')
                self.assertEqual(failed['result'], {'delivery': 'not_dispatched'})
                uncertain = self.json_response(await client.get(f"/api/approvals/{dispatched['id']}"))
                self.assertEqual(uncertain['status'], 'uncertain')
                replay = await self.decision(client, dispatched)
                self.assertEqual(replay.status_code, 409, replay.text)
                self.assertFalse((self.config.data_dir / 'workspace/skills/must-not-replay.md').exists())

                events = (self.json_response(await client.get('/api/events')))['events']
                deliveries = [event['detail']['approvalId'] for event in events
                              if event['type'] == 'action.dispatched']
                self.assertEqual(deliveries, [dispatched['id']])
        prompt, = self.model_prompts
        self.assertEqual(prompt.splitlines()[0], 'Wake once')

    async def test_callback_authentication_key_binding_and_rollback_preserve_receipts(self):
        requests = []

        def provider(request):
            requests.append(request)
            if request.method == 'POST' and request.url.host == 'oauth2.googleapis.com':
                return httpx.Response(200, json={
                    'access_token': 'synthetic-access-marker', 'refresh_token': 'synthetic-refresh-marker',
                    'expires_in': 3600, 'scope': ' '.join(SCOPES),
                })
            if request.method == 'GET' and request.url.host == 'openidconnect.googleapis.com':
                return httpx.Response(200, json={
                    'sub': 'synthetic-account', 'email': 'owner@example.com', 'email_verified': True,
                })
            self.fail(f'Unexpected synthetic provider request {request.method} {request.url}')

        callback_path = '/oauth/google/callback'

        async def begin(client):
            result = self.json_response(await client.post('/api/connections/google/start'))
            return parse_qs(urlparse(result['url']).query)

        async def callback(client, state):
            return await client.get(callback_path, params={'code': 'synthetic-code', 'state': state})

        async with self.service(provider=provider) as (_, client):
            unauthorized = await client.post('/api/connections/google/start')
            self.assertEqual(unauthorized.status_code, 401, unauthorized.text)
            forged = await callback(client, 'unknown-state')
            self.assertIn('OAuth state', self.json_response(forged, 409)['error'])
            self.assertFalse(requests)
            self.owner(client)
            abandoned = await begin(client)

        async with self.service(provider=provider) as (_, client):
            expired = await callback(client, abandoned['state'][0])
            self.assertIn('OAuth state', self.json_response(expired, 409)['error'])
            self.assertFalse(requests)
            self.owner(client)
            challenge = await begin(client)
            del client.headers['Authorization']
            connected = await callback(client, challenge['state'][0])
            self.assertEqual(connected.status_code, 200, connected.text)
            self.assertNotIn('synthetic-access-marker', connected.text)
            replay = await callback(client, challenge['state'][0])
            self.assertIn('OAuth state', self.json_response(replay, 409)['error'])
            token, identity = requests
            verifier = parse_qs(token.content.decode())['code_verifier'][0]
            pkce = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
            self.assertEqual(challenge['code_challenge'], [pkce])
            self.assertEqual(identity.headers['Authorization'], 'Bearer synthetic-access-marker')

            self.owner(client)
            approval = self.json_response(await client.post('/api/actions', json={
                'kind': 'skill.save', 'summary': 'Save the reviewed synthetic procedure',
                'payload': {'name': 'rollback-fixture', 'content': '# Procedure\n\nSynthetic step.'},
            }), 201)
            wrong_digest = await self.decision(client, approval, digest='0' * 64)
            self.assertEqual(wrong_digest.status_code, 409, wrong_digest.text)
            artifact = self.config.data_dir / 'workspace/skills/rollback-fixture.md'
            self.assertFalse(artifact.exists())
            completed = self.json_response(await self.decision(client, approval))
            self.assertEqual(completed['status'], 'completed')

        credential_path = self.config.data_dir / 'credentials/google.enc'
        body = credential_path.read_text(encoding='utf-8')
        self.assertNotIn('synthetic-refresh-marker', body)
        envelope = json.loads(body)
        self.assertEqual(envelope['version'], 2)
        cipher = CredentialCipher(self.config.encryption_secret)
        self.assertEqual(cipher.open(envelope, 'google')['identity']['id'], 'synthetic-account')
        with self.assertRaises(ValueError):
            cipher.open(envelope, 'another-connector')

        archive = self.root / 'backup.zip'
        await asyncio.to_thread(export_workspace, self.config.data_dir, self.config.database_path,
                                archive, 'conformance-build')
        rollback = self.root / 'rollback'
        wrong_key = 'different-conformance-credential-key'
        with self.assertRaisesRegex(ValueError, 'Could not unlock restored credentials with the original key'):
            await asyncio.to_thread(restore_workspace, archive, rollback, 'conformance-build', wrong_key)
        self.assertFalse(rollback.exists())
        report = await asyncio.to_thread(
            restore_workspace, archive, rollback, 'conformance-build', self.config.encryption_secret,
        )
        self.assertEqual(report['integrity'], 'ok')
        self.assertEqual(report['verifiedCredentials'], 1)

        restored = replace(self.config, root=rollback, data_dir=rollback / '.assistant',
                           database_dir=rollback / 'database')
        async with self.service(restored, provider=provider) as (_, client):
            self.owner(client)
            prior = self.json_response(await client.get(f"/api/approvals/{approval['id']}"))
            self.assertEqual(prior, completed)
            restored_artifact = restored.data_dir / 'workspace/skills/rollback-fixture.md'
            self.assertEqual(restored_artifact.read_text(encoding='utf-8'), artifact.read_text(encoding='utf-8'))
            retry = await self.decision(client, approval)
            self.assertEqual(retry.status_code, 409, retry.text)
            events = (self.json_response(await client.get('/api/events')))['events']
            receipts = [event for event in events if event['type'] == 'action.completed'
                        and event['detail']['approvalId'] == approval['id']]
            self.assertEqual(len(receipts), 1)
        self.assertEqual(len(requests), 2)
        self.assertEqual(credential_path.read_text(encoding='utf-8'), body)
