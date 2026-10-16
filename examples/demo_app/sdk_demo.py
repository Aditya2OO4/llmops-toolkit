"""SDK demo: nested spans (sync + asyncio) sent via the SDK. Prints the trace id as JSON.

Run with LLMOPS_URL / LLMOPS_API_KEY set. Exits 0 even when the server is down.
"""

from __future__ import annotations

import asyncio
import json

import llmops_toolkit as lo


async def child(i: int) -> None:
    with lo.span(f"async-child-{i}", attrs={"i": i}):
        await asyncio.sleep(0.01)


async def main() -> str:
    with lo.span("demo-root", attrs={"demo": True}) as root:
        with lo.span("sync-child"):
            pass
        await asyncio.gather(child(1), child(2))
    return root.trace_id


if __name__ == "__main__":
    lo.init(service="sdk-demo", env="ci")
    trace_id = asyncio.run(main())
    print(json.dumps({"trace_id": trace_id}))  # events flush at interpreter exit
