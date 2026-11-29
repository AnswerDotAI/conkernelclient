r"""High-level async kernel operations, lifecycle helpers, and protocol proxies for `ConKernelClient`.

Importing `conkernelclient.ops` is side-effect free (does not patch `Session.send`) and attaches convenience methods and properties onto `ConKernelClient`:

- Execution and iopub: `exec_drain`, `exec_ok`, `iopub_drain`, `iopub_flush`.
- Protocol requests and proxies: `shell_request`, `control_request`, `input_reply`, `interrupt`, plus `kc.cmd.<name>(...)` (shell), `kc.ctl.<name>(...)` (control), and stateful `kc.dap.<command>(...)` (Debug Adapter Protocol; trailing `_` escapes Python keywords like `continue_`).

Use `run_kernel` to launch and tear down a kernel cleanly, `reconnect` to restart and obtain fresh channels, and `iter_timeout` / `iopub_streams` when building wait loops or filtering stream outputs.

```{python}
rem = next(iter_timeout(5))
assert 0 < rem <= 5
msgs = [{"msg_type": "stream", "content": {"name": "stdout", "text": "hi\n"}}, {"msg_type": "status"}]
assert len(iopub_streams(msgs, "stdout")) == 1
```
"""
# - order: 2
# - title: Kernel operations and helpers

from contextlib import asynccontextmanager
from queue import Empty
import time

from fastcore.utils import nested_idx, patch
from jupyter_client.kernelspec import KernelSpec
from jupywire.ops import iopub_msgs, parent_id
from .core import ConKernelClient, ConKernelManager, DeadKernelError

__all__ = ['run_kernel', 'reconnect', 'iter_timeout', 'iopub_streams', 'default_timeout']

default_timeout = 10


@asynccontextmanager
async def run_kernel(
    kernel_name:str='python3',    # Kernelspec name to launch, or display name when `argv` is given
    argv:list[str]=None,          # Direct kernel argv bypassing kernelspec discovery
    manager_cls=ConKernelManager, # Manager class (e.g. a subclass customizing launch)
    **kwargs,                     # Passed to `km.start_kernel` (e.g. `env`, `cwd`)
): # Async context manager yielding `(km, kc)` and shutting down on exit
    "Start a named or direct-argv kernel, yield `(km, kc)` with started channels, and shut down on exit."
    manager_kwargs = dict(kernel_name=kernel_name)
    if argv is not None: manager_kwargs['kernel_spec'] = KernelSpec(argv=argv, display_name=kernel_name)
    km = manager_cls(**manager_kwargs)
    await km.start_kernel(**kwargs)
    kc = await km.client().start_channels()
    try: yield km, kc
    finally:
        kc.stop_channels()
        await km.shutdown_kernel(now=True)


async def reconnect(
    km:ConKernelManager,       # Running kernel manager to restart
    kc:ConKernelClient=None,   # Optional existing client whose channels are stopped first
) -> ConKernelClient:          # Freshly connected `ConKernelClient` with started channels
    "Restart `km`'s kernel (discarding interpreter state) and return a newly connected client."
    if kc is not None: kc.stop_channels()
    await km.restart_kernel(now=True)
    return await km.client().start_channels()


def iter_timeout(
    timeout:float=None,            # Total budget in seconds (`None` uses `default`)
    default:float=default_timeout, # Fallback timeout when `timeout` is `None` or falsy
): # Generator yielding positive remaining seconds using `time.monotonic()`
    "Yield remaining seconds until `timeout` expires, using monotonic time."
    end = time.monotonic() + (timeout or default)
    while (rem := end - time.monotonic()) > 0: yield rem


def iopub_streams(
    msgs:list[dict], # Raw iopub message dicts
    name:str=None,   # Optional stream filter (`'stdout'` or `'stderr'`)
) -> list[dict]:     # Matching `'stream'` messages
    "Return `'stream'` messages from `msgs`, optionally restricted to `name` (`'stdout'` or `'stderr'`)."
    streams = iopub_msgs(msgs, 'stream')
    return streams if name is None else [m for m in streams if m['content'].get('name') == name]


@patch
async def exec_drain(self:ConKernelClient, code:str, timeout:float=default_timeout, **kw) -> tuple[dict, list[dict]]:
    "Execute `code` via `run()` and return `(execute_reply, iopub_messages)`."
    msgs = [m async for m in self.run(code, timeout=timeout, **kw)]
    reply = next(m for m in msgs if m['msg_type'] == 'execute_reply')
    return reply, [m for m in msgs if m['channel'] == 'iopub']


@patch
async def exec_ok(self:ConKernelClient, code:str, timeout:float=default_timeout, **kw) -> tuple[dict, list[dict]]:
    "Run `exec_drain` and assert `reply['content']['status'] == 'ok'`."
    reply, outputs = await self.exec_drain(code, timeout=timeout, **kw)
    assert reply['content']['status'] == 'ok', reply['content']
    return reply, outputs


@patch
async def iopub_drain(self:ConKernelClient, msg_id:str, timeout:float=default_timeout) -> list[dict]:
    "Collect unmatched iopub messages parented to `msg_id` from the attached `JmsgQueues` until `idle` arrives."
    res = []
    for rem in iter_timeout(timeout):
        try: msg = await self.jmsgq.get('iopub', timeout=rem)
        except Empty: continue
        if parent_id(msg) != msg_id: continue
        res.append(msg)
        if msg.get('msg_type') == 'status' and nested_idx(msg, 'content', 'execution_state') == 'idle': return res
    raise TimeoutError(f"iopub idle not seen for {msg_id}")


@patch
async def iopub_flush(self:ConKernelClient, timeout:float=0.1) -> None:
    "Discard pending iopub messages from the attached `JmsgQueues`."
    try:
        while True: await self.jmsgq.get('iopub', timeout=timeout)
    except Empty: pass


@patch
def _pre_ipy(self:ConKernelClient):
    if not self.shell_channel.is_alive(): raise DeadKernelError()


@patch
def shell_request(self:ConKernelClient, msg_type:str, timeout:float=default_timeout, msg_id:str=None,
    subshell_id:str=None, metadata:dict=None, buffers:list=None, **content):
    "Send a named shell request with `content` as kwargs and return an awaitable for its reply."
    return self.request(msg_type, content, timeout=timeout, msg_id=msg_id, subshell_id=subshell_id, metadata=metadata, buffers=buffers)


@patch
def control_request(self:ConKernelClient, msg_type:str, timeout:float=default_timeout, **content):
    "Send a named control request with `content` as kwargs and return an awaitable for its reply."
    return self.request(msg_type, content, channel='control', timeout=timeout)


@patch
async def input_reply(self:ConKernelClient, value:str) -> None:
    "Answer the kernel's pending `input_request` (triggered by `input()` with `allow_stdin=True`)."
    self.input(value)


@patch
async def interrupt(self:ConKernelClient, timeout:float=5) -> dict:
    "Interrupt the running request via `interrupt_request` on the control channel and return the reply."
    return await self.control_request('interrupt_request', timeout=timeout)


class _ReqProxy:
    def __init__(self, kc, send, suffix='_request'): self.kc, self.send, self.suffix = kc, send, suffix
    def __getattr__(self, name):
        if name.startswith('_'): raise AttributeError(name)
        def _call(*, timeout=default_timeout, **content): return self.send(f"{name}{self.suffix}", timeout=timeout, **content)
        return _call


@patch(as_prop=True)
def cmd(self:ConKernelClient):
    "Shell requests as attribute calls (`await kc.cmd.history(...)` sends `history_request`)."
    return _ReqProxy(self, self.shell_request)


@patch(as_prop=True)
def ctl(self:ConKernelClient):
    "Control requests as attribute calls (`await kc.ctl.shutdown(restart=True)` sends `shutdown_request`)."
    return _ReqProxy(self, self.control_request)


class _DapProxy:
    def __init__(self, kc): self.kc, self.seq = kc, 0
    def __getattr__(self, command):
        if command.startswith('_'): raise AttributeError(command)
        if command.endswith('_') and not command.endswith('__'): command = command[:-1]
        async def _call(*, timeout=default_timeout, full=False, **arguments):
            self.seq += 1
            r = await self.kc.control_request('debug_request', timeout=timeout,
                type='request', seq=self.seq, command=command, arguments=arguments)
            return r if full else r['content']
        return _call


@patch(as_prop=True)
def dap(self:ConKernelClient):
    "Stateful Debug Adapter Protocol proxy cached per client (`await kc.dap.stackTrace(threadId=1)`)."
    if getattr(self, '_dap', None) is None: self._dap = _DapProxy(self)
    return self._dap
