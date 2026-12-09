"""Chromium authentication recovery against an isolated real API and synthetic token.

Build frontend/dist, then run from backend: python -m tests.ui_auth_acceptance.
"""
from pathlib import Path
import tempfile
import unittest

from playwright.sync_api import expect, sync_playwright

from harness.agents.workflows import research_workflow
from harness.core.config import Config
from tests.ui_acceptance import ROOT, TOKEN, runtime_factory, serve


class AuthUIAcceptance(unittest.TestCase):
    def test_validation_rejection_reconnect_and_late_responses(self):
        self.assertTrue((ROOT / "frontend/dist/index.html").is_file(), "Build frontend/dist first")
        with tempfile.TemporaryDirectory(prefix="harness-auth-ui-") as folder:
            root = Path(folder)
            config = Config(
                root=root, data_dir=root / ".assistant", port=0, token=TOKEN,
                api_key="synthetic-model-no-network", encryption_secret=TOKEN,
                frontend_dir=ROOT / "frontend/dist", browser_channel="chromium",
                run_token_reservation=100, daily_token_limit=100000,
            )
            with serve(config) as origin, sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                try:
                    page = browser.new_page()
                    page.set_default_timeout(15000)
                    errors, api_paths = [], []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.on("request", lambda request: api_paths.append(
                        request.url.split("/api", 1)[1]) if "/api/" in request.url else None)

                    def local_only(route):
                        if route.request.url.startswith(origin):
                            route.continue_()
                        else:
                            route.abort()

                    page.route("**/*", local_only)
                    page.goto(origin)
                    field = page.get_by_label("Workspace access token", exact=True)
                    connect = page.get_by_role("button", name="Connect workspace", exact=True)
                    rejected = "Workspace token was rejected or changed. Reconnect your workspace."
                    field.fill("synthetic-invalid-token")
                    connect.click()
                    expect(page.get_by_role("alert")).to_have_text(rejected)
                    expect(field).to_be_visible()
                    self.assertEqual(api_paths, ["/status"], "Invalid tokens must never mount connected views")
                    self.assertIsNone(page.evaluate("sessionStorage.getItem('harness-token')"))

                    page.route("**/api/status", lambda route: route.abort("connectionrefused"))
                    field.fill(TOKEN)
                    connect.click()
                    expect(page.get_by_role("alert")).to_contain_text("Cannot reach your assistant.")
                    expect(page.get_by_role("alert")).not_to_contain_text("rejected")
                    expect(connect).to_be_enabled()
                    page.unroute("**/api/status")

                    pending_status = []
                    page.route("**/api/status", lambda route: pending_status.append(route))
                    connect.click()
                    expect(connect).to_be_disabled()
                    expect(field).to_be_disabled()
                    self.assertIsNone(page.evaluate("sessionStorage.getItem('harness-token')"))
                    self.assertEqual(len(pending_status), 1)
                    pending_status.pop().continue_()
                    page.unroute("**/api/status")
                    expect(page.get_by_label("Choose chat")).to_be_visible()
                    expect(page.get_by_role("button", name="Disconnect workspace", exact=True)).to_be_visible()

                    pending_events = []
                    event_requests = []

                    def events(route):
                        event_requests.append(route)
                        if len(event_requests) == 1:
                            pending_events.append(route)
                        elif len(event_requests) == 2:
                            route.fulfill(status=401, json={"error": "Unauthorized"})
                        else:
                            route.continue_()

                    page.route("**/api/events", events)
                    page.get_by_role("navigation", name="Main navigation").get_by_role(
                        "button", name="Activity", exact=True).click()
                    page.get_by_role("button", name="Refresh", exact=True).click()
                    expect(field).to_be_visible()
                    expect(page.get_by_role("alert")).to_have_text(rejected)
                    self.assertIsNone(page.evaluate("sessionStorage.getItem('harness-token')"))
                    field.fill(TOKEN)
                    connect.click()
                    expect(page.get_by_role("heading", name="Activity log", exact=True)).to_be_visible()
                    expect(page.get_by_role("button", name="Disconnect workspace", exact=True)).to_be_visible()

                    with page.expect_response(lambda response: response.url.endswith("/api/events") and response.status == 401):
                        pending_events.pop().fulfill(status=401, json={"error": "Unauthorized"})
                    page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
                    expect(field).not_to_be_visible()
                    expect(page.get_by_role("button", name="Disconnect workspace", exact=True)).to_be_visible()
                    self.assertEqual(page.evaluate("sessionStorage.getItem('harness-token')"), TOKEN)
                    api_paths.clear()
                    page.evaluate("sessionStorage.setItem('harness-token', 'synthetic-stale-token')")
                    page.reload()
                    expect(field).to_be_visible()
                    expect(page.get_by_role("alert")).to_have_text(rejected)
                    self.assertEqual(api_paths, ["/status"], "Remembered tokens also require validation before mounting views")
                    self.assertIsNone(page.evaluate("sessionStorage.getItem('harness-token')"))
                    self.assertEqual(errors, [])
                finally:
                    browser.close()


    def test_retained_record_bookmarks_and_receipts_are_read_only(self):
        records = {}

        def seed(config, store):
            runtime = runtime_factory(config, store)
            approval = store.propose_approval(None, "skill.save", {}, "Exact taskless receipt approval")
            records["approval"] = approval["id"]
            records["receipt"] = store.list_notifications()[0]["id"]
            event = store.append_event("action.preflight-rejected", {
                "approvalId": approval["id"], "message": "Specific retained activity receipt",
            })
            records["event"] = event["id"]
            for index in range(105):
                store.append_event("fixture.distractor", {"index": index})
            workflow = store.create_workflow(research_workflow("Exact retained workflow receipt"))
            records["workflow"] = workflow["id"]
            store.update_task(workflow["id"], {"status": "running"})
            store.update_task(workflow["id"], {"status": "completed", "result": "Exact workflow result"})
            store.add_notification({
                "title": "Workflow receipt", "body": "Work is complete.", "taskId": workflow["id"],
                "dedupeKey": "workflow-completed:" + workflow["id"],
            })
            document = runtime.documents.save({
                "path": "memory/agent/retained-receipt.md",
                "content": "Document linked to an older activity record.",
                "sourceIds": ["event:" + event["id"]],
            }, privacy_revision=store.revision())
            records["document"] = document["id"]
            return runtime

        with tempfile.TemporaryDirectory(prefix="harness-links-ui-") as folder:
            root = Path(folder)
            config = Config(root=root, data_dir=root / ".assistant", port=0, token=TOKEN,
                            encryption_secret=TOKEN, frontend_dir=ROOT / "frontend/dist")
            with serve(config, seed) as origin, sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                try:
                    page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
                    writes = []
                    page.on("request", lambda request: writes.append(request.url)
                            if "/api/" in request.url and request.method != "GET" else None)

                    def connect():
                        page.get_by_label("Workspace access token", exact=True).fill(TOKEN)
                        page.get_by_role("button", name="Connect workspace", exact=True).click()

                    approval_url = f"{origin}/#/approvals?id={records['approval']}"
                    receipt_url = f"{origin}/#/inbox?id={records['receipt']}"
                    event_url = f"{origin}/#/activity?id={records['event']}"
                    document_url = f"{origin}/#/memory?id={records['document']}"
                    page.goto(f"{origin}/#/inbox")
                    connect()
                    receipt = page.get_by_role("article").filter(has_text="Exact taskless receipt approval")
                    receipt.get_by_role("button", name="Inspect receipt").click()
                    expect(page).to_have_url(receipt_url)
                    page.get_by_role("button", name="View approval", exact=True).click()
                    expect(page).to_have_url(approval_url)
                    expect(page.get_by_role("button", name="Approve this exact action")).to_be_visible()
                    page.go_back()
                    expect(page).to_have_url(receipt_url)
                    expect(receipt).to_be_visible()
                    page.go_forward()
                    expect(page).to_have_url(approval_url)
                    expect(page.get_by_role("heading", name="Exact taskless receipt approval")).to_be_visible()

                    page.evaluate("sessionStorage.setItem('harness-token', 'expired-fixture-token')")
                    page.reload()
                    expect(page.get_by_role("alert")).to_contain_text("Reconnect your workspace")
                    expect(page).to_have_url(approval_url)
                    connect()
                    expect(page.get_by_role("heading", name="Exact taskless receipt approval")).to_be_visible()

                    page.goto(document_url)
                    expect(page.get_by_label("Memory document content")).to_have_value(
                        "Document linked to an older activity record.")
                    page.get_by_text("Retained source references", exact=True).click()
                    page.get_by_role("button", name="Open source event").click()
                    expect(page).to_have_url(event_url)
                    expect(page.get_by_text("Specific retained activity receipt", exact=False)).to_be_visible()
                    page.reload()
                    expect(page.get_by_text("Specific retained activity receipt", exact=False)).to_be_visible()
                    page.get_by_role("button", name="View approval", exact=True).click()
                    expect(page).to_have_url(approval_url)

                    page.goto(f"{origin}/#/inbox")
                    page.get_by_role("article").filter(has_text="Workflow receipt").get_by_role(
                        "button", name="View workflow").click()
                    expect(page).to_have_url(f"{origin}/#/workflows?id={records['workflow']}")
                    expect(page.get_by_text("Exact retained workflow receipt", exact=True)).to_be_visible()

                    page.goto(f"{origin}/#/activity?id=missing-retained-event")
                    expect(page.get_by_role("alert")).to_contain_text("Activity event not found")
                    page.goto(f"{origin}/#/inbox?id=missing-inbox-receipt")
                    expect(page.get_by_role("alert")).to_contain_text("Inbox receipt not found")
                    self.assertEqual(writes, [], "Opening retained records must not mutate workspace data")
                finally:
                    browser.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
