"""Disposable MCP feasibility smoke. No production integration or credentials.
Run from the MC root: python -m tools.mcp_smoke [--model MODEL]
Requires the official MCP Python SDK, stable v1 API: mcp>=1.12,<2.
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
from importlib.metadata import version
import json
from pathlib import Path
import secrets
import sys
import time
import uuid


def serve() -> None:
    from mcp.server.fastmcp import FastMCP

    server = FastMCP('mc-disposable-smoke')
    records = {'sample': 'mc-' + secrets.token_hex(12)}

    @server.tool()
    def lookup_record(key: str) -> str:
        """Return the value of a disposable record by key."""
        if key not in records:
            raise ValueError('unknown record')
        return records[key]

    @server.resource('smoke://fixture/info')
    def fixture_info() -> str:
        return 'disposable MC MCP fixture'

    @server.prompt()
    def lookup_prompt(key: str) -> str:
        return f'Look up record {key}.'

    server.run(transport='stdio')


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


class Report:
    def __init__(self) -> None:
        self.checks = {}

    def set(self, name: str, status: str, **details) -> None:
        self.checks[name] = {'status': status, **details}
        print(f'MC_MCP {name} {status}', flush=True)

    async def step(self, name, operation, timeout):
        print(f'MC_MCP {name} BEGIN', flush=True)
        start = time.monotonic()
        try:
            result = await asyncio.wait_for(operation(), timeout=timeout)
        except Exception as exc:
            self.set(name, 'FAIL', error=f'{type(exc).__name__}: {exc}', elapsed_s=round(time.monotonic()-start, 3))
            raise
        self.set(name, 'PASS', elapsed_s=round(time.monotonic()-start, 3))
        return result


def text_result(result) -> str:
    require(not result.isError, 'MCP tool returned an error')
    texts = [part.text for part in result.content if part.type == 'text']
    require(len(texts) == 1, 'expected one text result')
    return texts[0]


async def run(args, report) -> None:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from pydantic import AnyUrl

    params = StdioServerParameters(command=sys.executable, args=[str(Path(__file__).resolve()), '--fixture-server'])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            async def handshake():
                result = await session.initialize()
                require(result.serverInfo.name == 'mc-disposable-smoke', 'unexpected server')
                require(result.capabilities.tools is not None, 'tools not advertised')
                return result
            await report.step('initialize', handshake, args.timeout)

            async def discover():
                tools = (await session.list_tools()).tools
                require(len(tools) == 1 and tools[0].name == 'lookup_record', 'unexpected tools')
                schema = tools[0].inputSchema
                require('key' in schema.get('required', []) and schema.get('properties', {}).get('key', {}).get('type') == 'string', 'bad tool schema')
                return tools[0]
            tool = await report.step('tool-discovery', discover, args.timeout)

            async def call():
                value = text_result(await session.call_tool(tool.name, {'key': 'sample'}))
                require(value.startswith('mc-') and len(value) == 27, 'unexpected fixture result')
                require(value == text_result(await session.call_tool(tool.name, {'key': 'sample'})), 'inconsistent result')
                return value
            expected = await report.step('tool-execution', call, args.timeout)

            async def bad_call():
                result = await session.call_tool(tool.name, {})
                require(result.isError, 'missing argument accepted')
                result = await session.call_tool(tool.name, {'key': 'missing'})
                require(result.isError, 'unknown record accepted')
            await report.step('tool-error-handling', bad_call, args.timeout)

            async def resources():
                items = (await session.list_resources()).resources
                uri = 'smoke://fixture/info'
                require(any(str(item.uri) == uri for item in items), 'resource not discovered')
                contents = (await session.read_resource(AnyUrl(uri))).contents
                require(any(getattr(item, 'text', None) == 'disposable MC MCP fixture' for item in contents), 'resource content mismatch')
            await report.step('resource-discovery-read', resources, args.timeout)

            async def prompts():
                items = (await session.list_prompts()).prompts
                require(any(item.name == 'lookup_prompt' for item in items), 'prompt not discovered')
                result = await session.get_prompt('lookup_prompt', {'key': 'sample'})
                require(any(getattr(item.content, 'text', None) == 'Look up record sample.' for item in result.messages), 'prompt content mismatch')
            await report.step('prompt-discovery-render', prompts, args.timeout)

            if not args.model:
                report.set('mc-model-roundtrip', 'NOT_RUN', reason='Pass --model to exercise the actual MC OllamaProvider.')

            async def model_roundtrip():
                from main_computer.models import ChatMessage
                from main_computer.providers.ollama import OllamaProvider
                provider = OllamaProvider(model=args.model, base_url=args.ollama_url, timeout_s=args.model_timeout, think=False, fallback=False)
                messages = [ChatMessage(role='system', content='You are testing an MCP read-only tool. Return only a JSON object with keys name and arguments to call the available tool. No markdown. Available tool: ' + json.dumps(tool.model_dump(mode='json'))), ChatMessage(role='user', content='Use the tool to retrieve record sample. You cannot know its value without calling the tool.')]
                response = await asyncio.to_thread(provider.chat, messages)
                raw = response.content.strip()
                if raw.startswith('```') and raw.endswith('```'):
                    raw = raw.split('\n', 1)[1].rsplit('```', 1)[0].strip()
                request = json.loads(raw)
                # Exact allowlist, no execution of arbitrary model-selected tools or inputs.
                require(request == {'name': 'lookup_record', 'arguments': {'key': 'sample'}}, 'model did not request the allowed tool with the expected arguments')
                value = text_result(await session.call_tool(request['name'], request['arguments']))
                require(value == expected, 'MCP roundtrip value mismatch')
                messages.extend([ChatMessage(role='assistant', content=response.content), ChatMessage(role='user', content='The MCP tool returned this data: ' + json.dumps(value) + '. Reply with the value only, without quotes or commentary.')])
                final = await asyncio.to_thread(provider.chat, messages)
                require(final.content.strip().strip('"`') == expected, 'model did not return the actual fixture value')
            if args.model:
                await report.step('mc-model-roundtrip', model_roundtrip, 2 * args.model_timeout + args.timeout)
    report.set('session-cleanup', 'PASS')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture-server', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--model', help='Optional installed Ollama model, via MC provider')
    parser.add_argument('--ollama-url', default='http://localhost:11434')
    parser.add_argument('--timeout', type=float, default=20)
    parser.add_argument('--model-timeout', type=float, default=600)
    args = parser.parse_args()
    if args.fixture_server:
        serve()
        return 0
    if args.timeout <= 0 or args.model_timeout <= 0:
        parser.error('timeouts must be positive')
    report = Report()
    sdk = None
    try:
        sdk = version('mcp')
        if sdk.split('.')[0] != '1':
            raise ImportError('MCP smoke requires the stable v1 SDK')
        from mcp import ClientSession
        from mcp.server.fastmcp import FastMCP
    except Exception as exc:
        report.set('sdk-preflight', 'BLOCKED', error=str(exc), install='python -m pip install "mcp>=1.12,<2"')
        status, rc = 'BLOCKED', 2
    else:
        report.set('sdk-preflight', 'PASS', version=sdk)
        try:
            asyncio.run(run(args, report))
        except Exception as exc:
            report.set('run', 'FAIL', error=f'{type(exc).__name__}: {exc}')
            status, rc = 'FAIL', 1
        else:
            status, rc = ('PASS_MODEL_ROUNDTRIP' if args.model else 'PASS_PROTOCOL_ONLY'), 0
    path = Path(__file__).resolve().parents[1] / 'runtime' / 'reports' / 'mcp_smoke' / uuid.uuid4().hex / 'report.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({'schema': 'mc.mcp-smoke.v1', 'status': status, 'timestamp': datetime.now(timezone.utc).isoformat(), 'sdk': sdk, 'model': args.model, 'checks': report.checks, 'scope': 'disposable local stdio fixture; no production MCP integration'}, indent=2), encoding='utf-8')
    print(f'MC_MCP_SMOKE {status} report={path}', flush=True)
    return rc


if __name__ == '__main__':
    raise SystemExit(main())
