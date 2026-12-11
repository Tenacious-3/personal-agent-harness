"""Explicit runtime diagnostics and the shared offline setup doctor."""
import asyncio
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
from uuid import uuid4

from harness.core.utils import now_ms
from harness.integrations.failures import ConnectorFailure
from harness.integrations.google import CALENDAR_SCOPE, GMAIL_READ_SCOPE, SHEETS_SCOPE
from harness.integrations.providers import CATALOG


def item(status, detail, recovery=None):
    return dict(status=status, detail=detail, recovery=recovery)


def inspect_storage(config):
    database_path = config.database_path
    stale = None
    try:
        with closing(sqlite3.connect(database_path.absolute().as_uri() + '?mode=rw', uri=True, timeout=1)) as db:
            row = db.execute("SELECT value FROM settings WHERE key='memoryProjectionStale'").fetchone()
            stale = bool(json.loads(row[0])) if row else False
            db.execute('BEGIN IMMEDIATE')
            try:
                db.execute("UPDATE settings SET value=value WHERE key='memory_revision'")
            finally:
                db.rollback()
        database = item('ready', 'SQLite accepted a write transaction and rolled it back.')
    except (OSError, ValueError, sqlite3.Error):
        database = item('unavailable', 'The workspace database could not pass the write probe.',
                        'Start the workspace once and check database mount permissions and available disk space.')
    try:
        with tempfile.TemporaryFile(dir=config.data_dir / 'workspace') as probe:
            probe.write(b'readiness')
            probe.flush()
        workspace = item('ready', 'The workspace directory accepted a temporary write.')
    except OSError:
        workspace = item('unavailable', 'The workspace directory could not accept a temporary write.',
                         'Check the workspace mount and its permissions.')
    if stale is None:
        projection = item('unavailable', 'The projection status could not be read from SQLite.',
                          'Restore database access and check again.')
    elif stale:
        projection = item('degraded', 'Readable memory files have a pending refresh.',
                          'Refresh readable files from Memory.')
    else:
        projection = item('ready', 'Readable memory projection has no recorded pending refresh.')
    return dict(database=database, workspace=workspace, projection=projection)


def executable(path):
    return Path(path).is_file() and os.access(path, os.X_OK)


async def browser_readiness(config):
    if config.browser_executable:
        available = executable(config.browser_executable)
    else:
        try:
            from playwright.async_api import async_playwright
            channel = config.browser_channel or ('msedge' if os.name == 'nt' else 'chromium')
            if channel == 'chromium':
                async with asyncio.timeout(5), async_playwright() as playwright:
                    available = executable(playwright.chromium.executable_path)
            else:
                name = {'msedge': 'msedge', 'chrome': 'google-chrome'}.get(channel, channel)
                available = bool(shutil.which(name))
                if os.name == 'nt' and not available:
                    product = {'msedge': 'Microsoft/Edge/Application/msedge.exe',
                               'chrome': 'Google/Chrome/Application/chrome.exe'}.get(channel)
                    if product:
                        available = any(executable(Path(root) / product)
                                        for key in ('PROGRAMFILES', 'PROGRAMFILES(X86)', 'LOCALAPPDATA')
                                        if (root := os.environ.get(key)))
        except Exception:
            available = False
    return item('configured', 'Browser executable found. A browser launch has not been verified.',
                'Open Browser to verify launch and manual control.') if available else item(
                    'unavailable', 'The configured browser executable was not found or was not executable.',
                    'Install the browser or set BROWSER_EXECUTABLE_PATH, then run the local check again.')


async def local_report(config):
    checks = await asyncio.to_thread(inspect_storage, config)
    checks['browser'] = await browser_readiness(config)
    checks['runtime'] = item('ready', 'Container runtime.' if config.container_mode else 'Native local runtime.')
    if config.container_mode:
        checks['browserControl'] = item('unverified', 'Container sign-in uses the Browser viewer.',
                                        'Open Browser from the same machine on a loopback address to verify manual control.')
    elif sys.platform.startswith('linux') and not (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')):
        checks['browserControl'] = item('unavailable', 'No desktop display was detected for a native browser window.',
                                        'Start the workspace in a desktop session or use the container Browser viewer.')
    else:
        checks['browserControl'] = item('unverified', 'Native sign-in uses a dedicated browser window.',
                                        'Open Browser to verify manual control.')
    checks['model'] = (item('unverified', 'A model credential is configured.', 'Run the model check to verify access.')
                       if config.api_key else item('unavailable', 'No model credential is configured.', 'Configure OPENAI_API_KEY.'))
    checks['google'] = (item('unverified', 'An OAuth client is configured. Saved authorization is not a live permission check.',
                             'Run the Google check to verify one granted read.')
                       if config.google_client_id and config.google_client_secret else
                       item('unavailable', 'Google OAuth client settings are missing.', 'Configure the Google OAuth client.'))
    return dict(check='local', checkedAt=now_ms(), checks=checks)


CONNECTOR_RECOVERY = {
    'authorization': ('Authorization expired or was revoked.', 'Reconnect the account, then check again.'),
    'permission': ('The provider did not grant the permission needed for this check.', 'Review the requested scopes or resource access.'),
    'throttled': ('The provider rate limited this check.', 'Wait before trying again.'),
    'unavailable': ('The provider is temporarily unavailable.', 'Check the provider status and try again later.'),
    'network': ('The provider could not be reached.', 'Check connectivity, then run the check again.'),
    'malformed': ('The provider returned an unexpected response.', 'Check the connection or server configuration.'),
    'rejected': ('The provider rejected this check.', 'Review the connector setup and try again.'),
}


def connector_failure(category=None):
    detail, recovery = CONNECTOR_RECOVERY.get(category, CONNECTOR_RECOVERY['rejected'])
    return item('degraded', detail, recovery)


async def check_google(runtime):
    status = await runtime.google.status()
    scopes = status.get('scopes', [])
    if not status.get('configured'):
        return item('unavailable', 'Google OAuth client settings are missing.', 'Configure the Google OAuth client.')
    if not status.get('connected'):
        return item('configured', 'An OAuth client is configured. No Google grant is saved.', 'Connect a Google account.')
    if GMAIL_READ_SCOPE in scopes:
        await runtime.google.list_mail(max_results=1)
        return item('ready', 'Google accepted a Gmail read. Other Google permissions were not checked.')
    if CALENDAR_SCOPE in scopes:
        start = datetime.now(timezone.utc)
        await runtime.google.list_events(start.isoformat(), (start + timedelta(hours=1)).isoformat(), max_results=1)
        return item('ready', 'Google accepted a Calendar read. Other Google permissions were not checked.')
    if SHEETS_SCOPE in scopes and status.get('capabilities', {}).get('sheets'):
        sheets = (await runtime.sheets.list())['sheets']
        if sheets:
            sheet = sheets[0]
            if sheet['access'] == 'spreadsheet':
                await runtime.sheets.tabs(sheet['id'])
                verified = 'Google accepted a registered spreadsheet metadata read.'
            else:
                await runtime.sheets.read(sheet['id'])
                verified = 'Google accepted a registered Sheets range read.'
            return item('ready', verified + ' Other Google permissions were not checked.')
    return item('unverified', 'The saved grant has no resource available for this read check.',
                'Grant Gmail or Calendar access, or register a sheet within the saved account permissions.')


async def check_connector(runtime, name, identifier):
    try:
        async with asyncio.timeout(25):
            if name == 'google':
                return await check_google(runtime)
            if name == 'mcp':
                unchanged = await runtime.mcp.check_catalogue(identifier)
                if unchanged is False:
                    return item('degraded', 'The MCP catalogue changed since the last discovery.',
                                'Discover the current catalogue and review its grants before running tools.')
                return item('ready', 'MCP accepted a catalogue read. No tools were invoked and saved grants were left unchanged.')
            provider = await runtime.providers.provider_status(name)
            if not provider['configured']:
                return item('unavailable', 'The provider origin is not configured.', 'Configure the provider in the local environment.')
            if not provider['connected']:
                return item('configured', 'The provider is configured. No authorization is saved.', 'Connect an authorized account.')
            await runtime.providers.check_access(name)
            operation = 'authorization check' if name == 'homeassistant' else 'bounded read'
            return item('ready', f'The provider accepted the {operation}. Other permissions were not checked.')
    except ConnectorFailure as error:
        return connector_failure(error.category)
    except TimeoutError:
        return connector_failure('network')
    except Exception:
        return connector_failure()


async def check_model(runtime):
    if not runtime.config.api_key:
        return item('unavailable', 'No model credential is configured.', 'Configure OPENAI_API_KEY.'), None
    if not runtime.store.has_usage_capacity(runtime.config.daily_token_limit, runtime.config.run_token_reservation):
        return item('degraded', 'The daily token budget cannot admit another run.', 'Wait for the next budget day or adjust your local budget.'), None
    run_id = str(uuid4())
    try:
        async with asyncio.timeout(25):
            await runtime.model('Reply with OK.', '', read_only=True, no_tools=True, diagnostic_run_id=run_id)
        result = item('ready', 'The configured model returned a reply.')
    except Exception as error:
        recovery = {401: 'Check the model API credential.', 403: 'Check model access for this credential.',
                    429: 'Check provider quota and rate limits, then try again.'}.get(
                        getattr(error, 'status_code', None), 'Check API access, quota and connectivity.')
        result = item('degraded', 'The model call did not complete.', recovery)
    return result, runtime.store.get_usage(run_id)


async def check(runtime, check_name, *, allow_model_usage=False, connector_id=None):
    if check_name not in ('local', 'google', 'model', 'mcp', *CATALOG):
        raise ValueError('Choose a supported readiness check')
    if check_name == 'mcp' and (not isinstance(connector_id, str) or not 1 <= len(connector_id) <= 100):
        raise ValueError('Choose one saved MCP server')
    if check_name == 'model' and allow_model_usage is not True:
        raise ValueError('Confirm that the model check may use model tokens')
    if check_name == 'local':
        report = await local_report(runtime.config)
    elif check_name == 'model':
        result, usage = await check_model(runtime)
        report = dict(check=check_name, checkedAt=now_ms(), checks={check_name: result})
        if usage:
            report['usage'] = {key: usage[key] for key in ('runId', 'status', 'inputTokens', 'outputTokens', 'reservedTokens')}
    else:
        result = await check_connector(runtime, check_name, connector_id)
        report = dict(check=check_name, checkedAt=now_ms(), checks={check_name: result})
    try:
        event = runtime.store.append_event('runtime.readiness', report)
    except sqlite3.Error:
        return {**report, 'recorded': False}
    return {**report, 'recorded': True, 'eventId': event['id']}
