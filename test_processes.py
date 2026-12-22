"""Several server processes over MCP stdio, starting with the browser closed, then a client that dies.

Run: python test_processes.py (throwaway browser on port 9344, it never touches the connector one)
"""

import asyncio
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
if sys.argv[1:] == ["launch"]:   # child role: open the browser and wait to be killed
    import server
    server._launch_once()
    print("ready", flush=True)
    time.sleep(120)
    sys.exit()

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

TMP = Path(tempfile.mkdtemp(prefix="bc_processes_"))
(TMP / "config.yaml").write_text(
    "cdp_url: 'http://127.0.0.1:9344'\nallowed_domains: [localhost]\ndelay_min: 0\ndelay_max: 0.1\n"
    f"profile_dir: '{(TMP / 'profile').as_posix()}'\ndb_path: '{(TMP / 'data' / 'jobs.db').as_posix()}'\n"
    "pace:\n  localhost: {gap_s: 0, loads_per_day: 1000}\n", encoding="utf-8")
ENV = {**os.environ, "BRAVE_CONNECTOR_CONFIG": str(TMP / "config.yaml")}
HTML = b"<!doctype html><title>P</title><label>Name<input></label><button>Next</button>"


@contextlib.asynccontextmanager
async def client():
    params = StdioServerParameters(command=sys.executable, args=["-X", "utf8", str(HERE / "server.py")], env=ENV)
    async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
        await s.initialize()

        async def call(name, **args):
            return "\n".join(getattr(c, "text", "") for c in (await s.call_tool(name, args)).content)
        yield call


async def process(n, url, barrier, tabs):
    async with client() as call:
        async def use(chat):
            out = await call("browser_open", url=url, chat=chat)
            assert '"id"' in out, out
            tab = json.loads(out)["id"]
            ref = re.search(r'"ref":"(f\d+)","type":"text"', await call("browser_fields", tab=tab, chat=chat)).group(1)
            for i in range(5):
                out = await call("browser_fill", tab=tab, ref=ref, value=f"{chat} {i}", chat=chat)
                assert "filled" in out, out
            assert f"{chat} 4" in await call("browser_read", tab=tab, chat=chat, with_values=True)
            tabs[chat] = tab
        await asyncio.gather(use(f"p{n}a"), use(f"p{n}b"))
        await barrier.wait()
        out = await call("browser_read", tab=tabs[f"p{(n + 1) % 3}a"], chat=f"p{n}a")
        assert "another chat" in out, out
        await barrier.wait()


async def main():
    async def serve(rd, wr):
        await rd.readuntil(b"\r\n\r\n")
        wr.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nConnection: close\r\nContent-Length: %d\r\n\r\n" % len(HTML) + HTML)
        await wr.drain()
        wr.close()
    web = await asyncio.start_server(serve, "localhost", 0)
    url = f"http://localhost:{web.sockets[0].getsockname()[1]}/"
    barrier, tabs = asyncio.Barrier(3), {}
    await asyncio.gather(*[process(n, url, barrier, tabs) for n in range(3)])
    # a new process with the same chat name gets its tabs back, with what they held
    async with client() as call:
        out = await call("browser_read", tab=tabs["p0a"], chat="p0a", with_values=True)
        assert "p0a 4" in out, out
        for chat in tabs:
            out = await call("browser_quit", chat=chat)
            assert "Closed 1" in out, out
        out = await call("browser_quit", chat="p0a", close_browser=True)
        assert "Closed the connector browser" in out, out
    print("OK: 3 processes with 2 chats each, tabs recovered after a restart")


def browser_answers() -> bool:
    try:
        return urllib.request.urlopen("http://127.0.0.1:9344/json/version", timeout=3).status == 200
    except OSError:
        return False


def survives_a_killed_client() -> bool:
    """Kill the server with its whole process tree, as clients do on exit: the browser must stay up."""
    p = subprocess.Popen([sys.executable, "-X", "utf8", __file__, "launch"], stdout=subprocess.PIPE, text=True, env=ENV)
    assert p.stdout.readline().strip() == "ready"
    subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
    time.sleep(3)
    return browser_answers()


async def close_browser():
    async with client() as call:
        print(await call("browser_quit", close_browser=True))


ok = False
try:
    asyncio.run(main())
    time.sleep(3)
    ok = os.name != "nt" or survives_a_killed_client()
    print("OK: the browser survived the killed server" if ok else "FAILED: the browser died with the server")
finally:
    if browser_answers():
        asyncio.run(close_browser())
        time.sleep(2)
    shutil.rmtree(TMP, ignore_errors=True)
sys.exit(0 if ok else 1)
