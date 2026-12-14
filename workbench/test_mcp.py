import sys, os, asyncio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import store
from domain import SAMPLE, NAME


def test_mcp(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "ROOT", tmp_path)
    k = store.submit(SAMPLE)
    store.work()

    async def check():
        params = StdioServerParameters(
            command=sys.executable,
            args=["app.py", "mcp"],
            env=dict(os.environ, WORKSPACE=str(tmp_path)),
        )
        async with stdio_client(params) as pipes:
            async with ClientSession(*pipes) as client:
                await client.initialize()
                assert len((await client.list_tools()).tools) >= 4
                for name, params in [
                    ("findings", {"run_id": k}),
                    ("history", {}),
                    ("compare_runs", {"current": k, "previous": k}),
                    (
                        "inspect_data",
                        {
                            a: v
                            for a, v in SAMPLE.items()
                            if a not in ("tax_bps", "discount_bps", "glossary")
                        },
                    ),
                ]:
                    result = await client.call_tool(name, params)
                    assert not result.isError, result.content

    asyncio.run(check())
