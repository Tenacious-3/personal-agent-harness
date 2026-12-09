import asyncio
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
import json
from unittest.mock import AsyncMock, patch

import httpx

from harness.agents.capabilities import AgentCapabilities
from harness.agents.tools import _build_tools
from harness.integrations.failures import ConnectorFailure, request_connector, response_failure
from tests.offline_loop import OfflineAsyncCase


class ConnectorFailureTests(OfflineAsyncCase):
    async def test_only_transient_reads_retry_and_retry_after_is_bounded(self):
        for status, category in ((401, 'authorization'), (403, 'permission'), (429, 'throttled'), (503, 'unavailable')):
            with self.subTest(status=status, category=category):
                failure = response_failure('Fixture', httpx.Response(status, text='private-token'))
                self.assertEqual(failure.category, category)
                self.assertNotIn('private-token', str(failure))
        schedule = format_datetime(datetime.now(timezone.utc) + timedelta(minutes=2), usegmt=True)
        for after in ('3', schedule):
            failure = ConnectorFailure('throttled', 'Try again later.', after)
            operation = AsyncMock(side_effect=failure)
            with self.assertRaises(ConnectorFailure):
                await request_connector('Fixture', operation, retry_read=True)
            operation.assert_awaited_once()

    async def test_overall_deadline_and_cancellation_prevent_another_attempt(self):
        async def hang():
            await asyncio.Event().wait()

        operation = AsyncMock(side_effect=hang)
        with patch('harness.integrations.failures.READ_DEADLINE', 0.01):
            with self.assertRaises(ConnectorFailure) as error:
                await request_connector('Fixture', operation, retry_read=True)
        self.assertEqual(error.exception.category, 'network')
        operation.assert_awaited_once()

        entered_backoff = asyncio.Event()

        async def pause(_):
            entered_backoff.set()
            await asyncio.Event().wait()

        operation = AsyncMock(side_effect=ConnectorFailure('throttled', 'Rate limited.', '1'))
        with patch('harness.integrations.failures.asyncio.sleep', side_effect=pause):
            task = asyncio.create_task(request_connector('Fixture', operation, retry_read=True))
            await asyncio.wait_for(entered_backoff.wait(), timeout=1)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        operation.assert_awaited_once()

    async def test_agent_tool_gets_typed_public_recovery(self):
        from agents import WebSearchTool, function_tool
        from agents.tool_context import ToolContext

        failure = ConnectorFailure('permission', 'Check scopes and resource access.')
        operate = AsyncMock(side_effect=failure)
        tools = _build_tools(AgentCapabilities(operate=operate), function_tool, WebSearchTool)
        tool = next(tool for tool in tools if tool.name == 'assistant_operation')
        arguments = json.dumps({'operation': 'gmail_read', 'argumentsJson': '{}'})
        context = ToolContext(context=None, tool_name=tool.name, tool_call_id='fixture', tool_arguments=arguments)
        result = await tool.on_invoke_tool(context, arguments)
        self.assertEqual(result, failure.public())
        operate.assert_awaited_once_with('gmail_read', '{}')
