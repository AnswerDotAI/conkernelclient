# conkernelclient

Concurrent-safe async Jupyter `KernelClient` and `KernelManager` over ZMQ.

## Background

Jupyter's `KernelClient` is designed around a single-threaded request-reply pattern: send one message on the shell channel, wait for its reply, then send the next. When multiple coroutines need to submit work concurrently — running cells in parallel, or letting an LLM tool loop run inspection queries while a computation is in flight — ZMQ sockets cannot be shared directly without losing FD wakeup edges or crossing replies between callers.

`conkernelclient` solves this with `ConKernelClient`, a drop-in replacement for `AsyncKernelClient` built on `jupywire.route.RouterOps` and `jupywire.ops.EvalOps`. It patches `Session.send` on first client creation so synchronous ZMQ sends never starve parked async readers, runs dedicated background pump tasks per channel, and routes every reply back to its caller by `parent_header.msg_id`.

## Installation

```bash
pip install conkernelclient
```

## How to use

Use `run_kernel` to start a kernel and connect a `ConKernelClient` with automatic teardown, or use `ConKernelManager` directly as a drop-in replacement for `AsyncKernelManager`:

```python
import asyncio
from conkernelclient import run_kernel

async with run_kernel() as (km, kc):
    r = await kc.reply('2 + 1', timeout=5)
    assert r['content']['status'] == 'ok'

    # Concurrent calls route each reply to its own waiter
    a, b = await asyncio.gather(kc.reply('x = 2'), kc.reply('y = 3'))
    outs = await kc.exec_outs('print(x + y)')
```

See `conkernelclient.core` for lifecycle, readiness, and death detection, and `conkernelclient.ops` for execution composites, `eval`/`eval_expr`, `cmd`/`ctl` proxies, and `reconnect`. `jupywire.route.RouterOps` provides `kc.dap` for debugger commands.
