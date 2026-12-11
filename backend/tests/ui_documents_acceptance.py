"""Document tools -> real SQLite/files -> Chromium review -> persistent restart."""
import json
from datetime import datetime, timezone
import re
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx
from playwright.sync_api import expect,sync_playwright

from harness.application.runtime import Runtime
from harness.core.config import Config
from tests.ui_acceptance import ROOT,TOKEN,serve


class DocumentUIAcceptance(unittest.TestCase):
    def test_nightly_dream_browser_settings_and_dated_document(self):
        clock = [int(datetime(2026, 3, 8, 6, 58, tzinfo=timezone.utc).timestamp() * 1000)]
        calls = []

        async def runner(config, prompt, context, caps):
            self.assertTrue(caps.read_only)
            self.assertIsNone(caps.operate)
            self.assertFalse(caps.web_search)
            calls.append(context)
            caps.on_usage(5, 5)
            return json.dumps(dict(facts='The retained conversation records a release checklist.',
                inferences='The checklist could be reused.', lessons='Retain durable work.',
                followUp='Review the draft in Memory.'))

        def factory(config, store):
            if not store.list_messages():
                store.add_message('user', 'Planned a release checklist.')
            return Runtime(config, store=store, runner=runner)

        with tempfile.TemporaryDirectory(prefix='harness-nightly-dream-ui-') as folder:
            root = Path(folder)
            config = Config(root=root, data_dir=root / '.assistant', port=0, token=TOKEN,
                            api_key='ci-test-only', encryption_secret=TOKEN,
                            frontend_dir=ROOT / 'frontend/dist', browser_channel='chromium',
                            run_token_reservation=100, daily_token_limit=100000)
            with (sync_playwright() as playwright,
                  patch('harness.application.runtime.now_ms', side_effect=lambda: clock[0]),
                  patch('harness.scheduling.nightly_dreams.now_ms', side_effect=lambda: clock[0])):
                browser = playwright.chromium.launch()
                try:
                    page = browser.new_page(viewport={'width': 1440, 'height': 1000},
                                            timezone_id='Asia/Tokyo', locale='en-US')

                    def connect(origin):
                        page.goto(origin + '/#/schedules')
                        page.get_by_label('Workspace access token', exact=True).fill(TOKEN)
                        page.get_by_role('button', name='Connect workspace', exact=True).click()

                    with serve(config, factory) as origin:
                        connect(origin)
                        expect(page.get_by_text('Timezone: America/Toronto (Workspace default).', exact=True)).to_be_visible()
                        page.get_by_role('button', name='Use browser timezone').click()
                        expect(page.get_by_text('Timezone: Asia/Tokyo (Browser setting).', exact=True)).to_be_visible(timeout=10000)
                        page.get_by_label('Nightly dream IANA timezone').fill('America/Toronto')
                        page.get_by_role('button', name='Save nightly dream timezone').click()
                        expect(page.get_by_text('Timezone: America/Toronto (Manual override).', exact=True)).to_be_visible()
                        expect(page.get_by_text('Next dream:', exact=False)).to_contain_text('3:00 AM')
                        page.get_by_role('button', name='Disable nightly dreams').click()
                        expect(page.get_by_text('Nightly dreams are off.', exact=True)).to_be_visible()
                        page.get_by_role('button', name='Enable nightly dreams').click()
                        expect(page.get_by_text('Next dream:', exact=False)).to_contain_text('3:00 AM')
                        clock[0] += 120000
                        page.get_by_role('button', name='More tools', exact=True).click()
                        page.get_by_role('button', name='Inbox', exact=True).click()
                        expect(page.get_by_text('Nightly dream ready', exact=True)).to_have_count(1, timeout=10000)
                        page.get_by_role('button', name='Open nightly dream', exact=True).click()
                        expect(page.get_by_role('heading', name='memory/dreams/2026-03-08.md')).to_be_visible()
                        expect(page.get_by_text('The retained conversation records a release checklist.', exact=False)).to_be_visible()
                        page.get_by_role('button', name='Memory', exact=True).click()
                        page.get_by_role('button', name='Open document memory/dreams/2026-03-08.md').click()
                        expect(page.get_by_label('Memory document content')).to_have_value(re.compile('Proposed follow-up'))
                        expect(page.get_by_label('Memory document path')).to_be_disabled()
                    self.assertTrue((root / '.assistant/workspace/memory/dreams/2026-03-08.md').is_file())
                    config.port = 0
                    with serve(config, factory) as restarted:
                        connect(restarted)
                        expect(page.get_by_text('Timezone: America/Toronto (Manual override).', exact=True)).to_be_visible()
                        page.get_by_role('button', name='More tools', exact=True).click()
                        page.get_by_role('button', name='Inbox', exact=True).click()
                        expect(page.get_by_text('Nightly dream ready', exact=True)).to_have_count(1)
                        page.get_by_role('article').filter(has_text='Nightly dream ready').get_by_role('button', name='Inspect receipt').click()
                        page.reload()
                        page.get_by_role('button', name='Open nightly dream', exact=True).click()
                        expect(page.get_by_role('heading', name='memory/dreams/2026-03-08.md')).to_be_visible()
                    self.assertEqual(len(calls), 1)
                    self.assertIn('Planned a release checklist', calls[0])
                finally:
                    browser.close()

    def test_import_context_copy_preview_confirm_and_restart(self):
        def factory(config, store):
            store.set_setting('nightlyDreamEnabled', False)
            return Runtime(config, store=store)

        with tempfile.TemporaryDirectory(prefix='harness-context-import-ui-') as folder:
            root = Path(folder)
            config = Config(root=root, data_dir=root / '.assistant', port=0, token=TOKEN,
                            encryption_secret=TOKEN, frontend_dir=ROOT / 'frontend/dist',
                            browser_channel='chromium')
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                try:
                    context = browser.new_context(permissions=['clipboard-read', 'clipboard-write'],
                                                  viewport={'width': 1280, 'height': 1000})
                    page = context.new_page()
                    offsite = []
                    def local_only(route):
                        if route.request.url.startswith('http://127.0.0.1:'):
                            route.continue_()
                        else:
                            offsite.append(route.request.url)
                            route.abort()
                    page.route('**/*', local_only)

                    def connect(origin, destination=''):
                        page.goto(origin + destination)
                        page.get_by_label('Workspace access token', exact=True).fill(TOKEN)
                        page.get_by_role('button', name='Connect workspace', exact=True).click()

                    def open_form():
                        page.get_by_role('button', name='Open context import').click()

                    payload = json.dumps(dict(formatVersion=1, sourceService='ChatGPT',
                        scope='One conversation only; other chats are unavailable.', generatedAt=None,
                        facts=[dict(text='<img data-context-fixture src=x> Cedar provenance.',
                                    basis='explicit_user_statement', sourceReference='Visible earlier reply'),
                               dict(text='Deselected amber entry.', basis='inference')]))
                    with serve(config, factory) as origin:
                        connect(origin)
                        page.get_by_role('button', name='Memory', exact=True).click()
                        open_form()
                        for provider in ('ChatGPT', 'Claude', 'Other', 'ChatGPT'):
                            page.get_by_label('Source provider').select_option(provider)
                            page.get_by_role('button', name='Copy handoff prompt').click()
                            expect(page.get_by_text('Handoff prompt copied.', exact=True)).to_be_visible()
                            self.assertIn('sourceService: ' + provider, page.evaluate('navigator.clipboard.readText()'))
                        page.get_by_label('Source conversation or project label (optional)').fill('Desktop fixture')
                        page.get_by_label('Pasted handoff').fill(payload)
                        page.get_by_role('button', name='Preview handoff').click()
                        expect(page.get_by_text('other chats are unavailable.', exact=False)).to_be_visible()
                        expect(page.get_by_text('Date: Unknown', exact=True).first).to_be_visible()
                        page.get_by_label('Edit item 1').fill('Cedar provenance reviewed before saving.')
                        page.get_by_label('Include item 2').uncheck()
                        page.get_by_role('button', name='Import 1 item', exact=True).click()
                        receipt = page.get_by_label('Import receipt')
                        expect(receipt.get_by_role('heading', name='Context imported')).to_be_visible()
                        expect(receipt.get_by_role('button', name='Open imported source 1')).to_be_visible()
                        receipt.get_by_role('button', name='Open imported source 1').click()
                        original = page.get_by_label('Original source')
                        expect(original.get_by_text('Visible earlier reply', exact=False)).to_be_visible()
                        self.assertEqual(page.locator('[data-context-fixture]').count(), 0)
                        source_hash = page.evaluate('location.hash')
                        original.get_by_role('button', name='Open imported memory document').click()
                        expect(page.get_by_label('Memory document content')).to_have_value(
                            re.compile('Cedar provenance reviewed before saving.'))
                        self.assertNotIn('Deselected amber', page.locator('body').inner_text())

                        page.set_viewport_size({'width': 390, 'height': 844})
                        page.goto(origin + '/#/memory')
                        open_form()
                        page.get_by_label('Source conversation or project label (optional)').fill('Desktop fixture')
                        page.get_by_label('Pasted handoff').fill(payload)
                        page.get_by_role('button', name='Preview handoff').click()
                        expect(page.get_by_text('This exact handoff already has a receipt.', exact=True)).to_be_visible()
                        page.get_by_role('button', name='Import 2 items', exact=True).click()
                        expect(receipt.get_by_role('heading', name='Handoff already imported')).to_be_visible()
                        self.assertEqual(receipt.get_by_role('button', name=re.compile('Open imported source')).count(), 1)

                        page.get_by_label('Source provider').select_option('Claude')
                        page.get_by_label('Pasted handoff').fill('## Scope\nOne visible chat.\n## Uncertainties\n- Confirm orchard date')
                        page.get_by_role('button', name='Preview handoff').click()
                        expect(page.get_by_role('heading', name='Uncertainties')).to_be_visible()
                        self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1'))
                        page.get_by_role('button', name='Import 1 item', exact=True).click()
                        expect(receipt.get_by_role('heading', name='Context imported')).to_be_visible()

                    config.port = 0
                    with serve(config, factory) as restarted:
                        connect(restarted, '/' + source_hash)
                        original = page.get_by_label('Original source')
                        expect(original.get_by_text('Visible earlier reply', exact=False)).to_be_visible()
                        original.get_by_role('button', name='Forget imported source', exact=True).click()
                        original.get_by_role('button', name='Confirm forget imported source', exact=True).click()
                        expect(original).to_have_count(0)
                        page.goto(restarted + '/' + source_hash)
                        expect(page.get_by_text('Imported source not found', exact=False)).to_be_visible()
                    self.assertEqual(offsite, [])
                finally:
                    browser.close()

    def test_agent_documents_owner_review_and_restart(self):
        original_refs = []

        async def runner(config,prompt,context,caps):
            if prompt == 'Save another storage note from the first conversation source.':
                await caps.operate('memory_documents', json.dumps(dict(action='save',
                    path='memory/agent/project/stale-after-restart.md', content='sqlite is still the storage engine.',
                    sourceIds=original_refs)))
                caps.on_usage(10, 10)
                return 'Saved a new inference from the original source.'
            doc_source=context.split('USER [')[-1].split(']')[0]
            refs=['message:'+doc_source]
            original_refs[:] = refs
            first=await caps.operate('memory_documents',json.dumps(dict(action='save',path='memory/agent/project/architecture.md',content='SQLite stores authoritative state.',sourceIds=refs)))
            await caps.operate('memory_documents',json.dumps(dict(action='save',path='memory/agent/procedures/review.md',content='Review actual execution receipts.',sourceIds=refs)))
            await caps.operate('memory_documents',json.dumps(dict(action='save',path='memory/agent/project/storage.md',content='SQLite is the project storage engine.',sourceIds=refs)))
            await caps.operate('memory_documents',json.dumps(dict(action='save',id=first['id'],expectedRevision=first['revision'],path=first['path'],content='SQLite stores authoritative state; readable files are projections.',sourceIds=refs)))
            caps.on_usage(10,10)
            return 'Created two sourced documents and updated the architecture document.'
        def factory(config,store):
            store.set_setting('nightlyDreamEnabled',False)
            return Runtime(config,store=store,runner=runner)
        with tempfile.TemporaryDirectory(prefix='harness-documents-ui-') as folder:
            root=Path(folder)
            config=Config(root=root,data_dir=root/'.assistant',port=0,token=TOKEN,api_key='ci-test-only',encryption_secret=TOKEN,frontend_dir=ROOT/'frontend/dist',browser_channel='chromium',run_token_reservation=100,daily_token_limit=100000)
            with sync_playwright() as playwright:
                browser=playwright.chromium.launch()
                try:
                    page=browser.new_page(viewport={'width':1440,'height':1000})
                    errors=[]; external=[]
                    page.on('pageerror',lambda error:errors.append(str(error)))
                    def local_only(route):
                        if route.request.url.startswith('http://127.0.0.1:'):route.continue_()
                        else:external.append(route.request.url);route.abort()
                    page.route('**/*',local_only)
                    with serve(config,factory) as origin:
                        page.goto(origin)
                        page.get_by_label('Workspace access token',exact=True).fill(TOKEN)
                        page.get_by_role('button',name='Connect workspace',exact=True).click()
                        page.get_by_label('Message your assistant',exact=True).fill('Remember the verified project architecture and review process.')
                        page.get_by_role('button',name='Send message',exact=True).click()
                        expect(page.get_by_text('Created two sourced documents and updated the architecture document.',exact=True)).to_be_visible()
                        page.get_by_role('button',name='Memory',exact=True).click()
                        procedure_button=page.get_by_role('button',name='Open document memory/agent/procedures/review.md',exact=True)
                        procedure_button.click()
                        editor=page.get_by_label('Memory document content',exact=True)
                        editor.fill('Unsaved procedure edits.')
                        page.reload()
                        expect(editor).to_have_value('Unsaved procedure edits.')
                        with httpx.Client(base_url=origin,trust_env=False,headers={'Authorization':'Bearer '+TOKEN}) as api:
                            procedure=next(doc for doc in api.get('/api/memory-documents').json()['documents']
                                           if doc['path'].endswith('/review.md'))
                            current=api.get('/api/memory-documents/'+procedure['id']).json()
                            new_content='Review actual execution receipts. Record the latest saved decision.'
                            saved=api.post('/api/memory-documents',json=dict(id=current['id'],path=current['path'],
                                content=new_content,sourceIds=current['sourceIds'],expectedRevision=current['revision'],
                                privacyRevision=current['privacyRevision']))
                            saved.raise_for_status()
                        page.get_by_role('button',name='Close document',exact=True).click()
                        procedure_button.click()
                        expect(editor).to_have_value('Unsaved procedure edits.')
                        expect(page.get_by_role('button',name='Save reviewed document',exact=True)).to_be_disabled()
                        page.get_by_text('View current saved document',exact=True).click()
                        expect(page.get_by_text(new_content,exact=True)).to_be_visible()
                        page.get_by_role('button',name='Discard document draft',exact=True).click()
                        expect(editor).to_have_value(new_content)
                        page.get_by_role('button',name='Open document memory/agent/project/architecture.md',exact=True).click()
                        expect(page.get_by_label('Memory document content',exact=True)).to_have_value('SQLite stores authoritative state; readable files are projections.')
                        page.get_by_label('Memory document path',exact=True).fill('memory/agent/project/decisions.md')
                        page.get_by_label('Memory document content',exact=True).fill('Owner correction: Postgres stores authoritative state; readable files are projections.')
                        page.get_by_role('button',name='Save reviewed document',exact=True).click()
                        expect(page.get_by_text('Reviewed document saved. Your correction is protected.',exact=True)).to_be_visible()
                        self.assertFalse((root/'.assistant/workspace/memory/agent/project/architecture.md').exists())
                        self.assertIn('Owner correction',(root/'.assistant/workspace/memory/agent/project/decisions.md').read_text())
                        page.get_by_role('button',name='Open document memory/agent/project/storage.md',exact=True).click()
                        expect(page.get_by_text('put this document on hold',exact=False)).to_be_visible()
                        self.assertNotIn('SQLite',(root/'.assistant/workspace/memory/agent/project/storage.md').read_text())
                        page.set_viewport_size({'width':390,'height':844})
                        self.assertTrue(page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
                        with httpx.Client(base_url=origin,trust_env=False,headers={'Authorization':'Bearer '+TOKEN}) as api:
                            docs=api.get('/api/memory-documents').json()['documents']
                            reviewed=next(doc for doc in docs if doc['path'].endswith('/decisions.md'))
                            self.assertEqual(reviewed['provenance'],'user_reviewed')
                            self.assertEqual(reviewed['revision'],3)
                            found=api.post('/api/recall/search',json={'query':'Owner correction'}).json()['results']
                            self.assertIn(reviewed['id'],[item['id'] for item in found])
                    config.port=0
                    with serve(config,factory) as restarted:
                        with httpx.Client(base_url=restarted,trust_env=False,headers={'Authorization':'Bearer '+TOKEN}) as api:
                            docs=api.get('/api/memory-documents').json()['documents']
                            self.assertEqual(len(docs),3)
                            self.assertTrue(next(doc for doc in docs if doc['path'].endswith('/storage.md'))['needsReview'])
                        page.goto(restarted)
                        page.get_by_label('Workspace access token',exact=True).fill(TOKEN)
                        page.get_by_role('button',name='Connect workspace',exact=True).click()
                        page.get_by_label('Message your assistant', exact=True).fill('Save another storage note from the first conversation source.')
                        page.get_by_role('button', name='Send message', exact=True).click()
                        expect(page.get_by_text('Saved a new inference from the original source.', exact=True)).to_be_visible()
                        page.get_by_role('button',name='Memory',exact=True).click()
                        page.get_by_role('button', name='Open document memory/agent/project/stale-after-restart.md', exact=True).click()
                        expect(page.get_by_text('put this document on hold', exact=False)).to_be_visible()
                        self.assertNotIn('sqlite', (root/'.assistant/workspace/memory/agent/project/stale-after-restart.md').read_text())
                        with httpx.Client(base_url=restarted, trust_env=False, headers={'Authorization': 'Bearer '+TOKEN}) as api:
                            results = api.post('/api/recall/search', json={'query': 'SQLite'}).json()['results']
                            self.assertEqual(results[0]['title'], 'memory/agent/project/decisions.md')
                            self.assertNotIn('memory/agent/project/stale-after-restart.md', [result['title'] for result in results])
                        page.get_by_role('button',name='Open document memory/agent/project/decisions.md',exact=True).click()
                        deleted_bookmark=page.url
                        page.get_by_role('button',name='Remove document',exact=True).click()
                        expect(page.get_by_text('Document and its versions removed. Source conversations are retained.',exact=True)).to_be_visible()
                        self.assertFalse((root/'.assistant/workspace/memory/agent/project/decisions.md').exists())
                        page.goto(deleted_bookmark)
                        expect(page.get_by_role('alert')).to_contain_text('Memory document not found')
                    self.assertEqual(errors,[])
                    self.assertEqual(external,[])
                finally:browser.close()


if __name__=='__main__':unittest.main(verbosity=2)
