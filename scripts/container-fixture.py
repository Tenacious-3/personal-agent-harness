"""Explicit test-image-only server; never shipped in the runtime image."""
from datetime import datetime, timezone
from pathlib import Path
import json
import os
import uvicorn

from harness.api.server import create_app
from harness.application.runtime import Runtime
from harness.core.config import load_config
from tests.browser_sign_in_fixture import SignInFixture


DREAM_DUE = int(datetime(2026, 3, 8, 3, tzinfo=timezone.utc).timestamp() * 1000)


async def synthetic_runner(config, prompt, context, caps):
    caps.on_usage(3, 3)
    if prompt.startswith('Reflect on recent retained conversations and activity.'):
        if caps.operate or caps.web_search or not caps.read_only:
            raise AssertionError('Nightly dream received action capabilities')
        return json.dumps(dict(facts='Synthetic dated container reflection', inferences='', lessons='', followUp=''))
    return "Synthetic container acceptance result"


class ContainerRuntime(Runtime):
    async def tick(self, now=None):
        await super().tick(now=DREAM_DUE if now is None else now)


def runtime_factory(config, store):
    browser = SignInFixture(config.data_dir / 'browser-profile', channel='chromium')
    runtime = ContainerRuntime(config, store=store, runner=synthetic_runner, browser=browser)
    if not runtime.nightly_dreams.schedule():
        store.save_memory(dict(text='Synthetic retained material for a dated dream', provenance='explicit', source='fixture'))
        runtime.nightly_dreams.configure({'timezone': 'UTC', 'nightlyDreamEnabled': True}, now=DREAM_DUE - 60000)
    return runtime


config = load_config()
if config.api_key != "synthetic-container-no-network":
    raise RuntimeError("Container fixture requires the explicit synthetic test configuration")
Path(os.environ["HOME"]).mkdir(parents=True, exist_ok=True)
uvicorn.run(create_app(config, runtime_factory), host=config.listen_host, port=config.port,
            workers=1, proxy_headers=False, access_log=False)
