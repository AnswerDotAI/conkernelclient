"""Concurrent-safe async Jupyter `KernelClient` and `KernelManager` over ZMQ.

`ConKernelClient` combines `jupywire.route.RouterOps`, `jupywire.ops.EvalOps`, and `jupyter_client.AsyncKernelClient`. Background pump tasks drain each ZMQ channel into `route`, demultiplexing concurrent `reply()`, `request()`, and `run()` callers by `parent_header.msg_id` while unmatched traffic flows to `on_jmsg` (or `JmsgQueues`). Importing this module is side-effect free; constructing the first `ConKernelClient` calls `apply_session_patch` so synchronous `Session.send` calls never starve parked async ZMQ readers.

```{python}
from conkernelclient import run_kernel

async with run_kernel("ipymini", ["ipymini", "-f", "{connection_file}"]) as (km, kc):
    a, b = await asyncio.gather(kc.reply("x = 2"), kc.reply("y = 3"))
    assert a["content"]["status"] == "ok" and b["content"]["status"] == "ok"
```

Readiness uses JEP 65 `iopub_welcome` when the kernel supports it and falls back to `jupyter_client`'s probe loop otherwise. Transport loss or three consecutive missed heartbeat echoes synthesize a `dead` status that fails pending waiters with `DeadKernelError`; calling `send` on a closed socket raises `DeadKernelError`, and calling `execute` while channels are stopped raises `RuntimeError`.
"""
# - order: 1
# - title: Concurrent client and manager

from queue import Empty
import asyncio, inspect, logging, time, zmq.asyncio

from jupyter_client import AsyncKernelClient, AsyncKernelManager
from jupyter_client.session import Session
from jupywire.ops import EvalOps
from jupywire.route import DeadKernelError, RouterOps
from traitlets import Type, default
from zmq.error import ZMQError

__all__ = ['ConKernelManager', 'ConKernelClient', 'apply_session_patch']

_log = logging.getLogger(__name__)


def _send(self, stream, msg_or_type, content=None, parent=None, ident=None,
    buffers=None, track=False, header=None, metadata=None):
    msg = self._orig_send(stream, msg_or_type, content=content, parent=parent,
        ident=ident, buffers=buffers, track=track, header=header, metadata=metadata)
    # Session.send sends via a sync shadow socket whose libzmq process_commands() can consume the
    # FD edge a buffered reply signalled; calling async .get(zmq.EVENTS) (never .getsockopt())
    # reschedules pyzmq's _handle_events for pending recv/poll futures.
    if stream:
        if hasattr(stream, 'io_thread'): stream.io_thread.socket.get(zmq.EVENTS)
        elif hasattr(stream, 'get'): stream.get(zmq.EVENTS)
    return msg


def _dead_status() -> dict:
    return dict(channel='iopub', msg_type='status', header={}, parent_header={},
        content=dict(execution_state='dead'), buffers=[])


class ConKernelClient(RouterOps, EvalOps, AsyncKernelClient):
    "Drop-in `AsyncKernelClient` with concurrent-safe ZMQ sends, background channel pumps, and `jupywire` routing/eval mixins."
    def __init__(self, *args, **kwargs):
        apply_session_patch()
        for k in ('curve_publickey', 'curve_secretkey'):
            if isinstance(kwargs.get(k), str): kwargs[k] = kwargs[k].encode()
        super().__init__(*args, **kwargs)

    def _check_alive(self):
        if not self.channels_running: raise RuntimeError("Channels not running")
        pumps = getattr(self, '_pumps', None)
        if not pumps or any(t.done() for t in pumps): raise DeadKernelError('kernel died')

    async def _deliver(self, msg):
        r = self.route(msg)
        if inspect.isawaitable(r): await r

    async def _pump(self, name):
        ch = getattr(self, f'{name}_channel')
        try:
            while True: await self._deliver(dict(await ch.get_msg(timeout=None), channel=name))
        except asyncio.CancelledError: raise
        except Exception as e:
            _log.warning(f"{name} pump died: {e}")
            await self._deliver(_dead_status())

    async def _watch_hb(self):
        misses = 0
        while True:
            await asyncio.sleep(self.hb_channel.time_to_dead)
            misses = 0 if self.hb_channel.is_beating() else misses + 1
            if misses >= 3: return await self._deliver(_dead_status())

    async def start_channels(
        self,
        shell:bool=True,   # Start shell channel and pump
        iopub:bool=True,   # Start iopub channel and pump
        stdin:bool=True,   # Start stdin channel and pump
        hb:bool=True,      # Start heartbeat channel and death watcher
        control:bool=True, # Start control channel and pump
    ) -> "ConKernelClient": # `self`, ready for requests
        "Start ZMQ channels, wait for kernel readiness, and launch background router pumps and heartbeat watcher."
        super().start_channels(shell=shell, iopub=iopub, stdin=stdin, hb=hb, control=control)
        await self.wait_for_ready()
        self._init_router()
        chans = [c for c, on in (('shell', shell), ('iopub', iopub), ('stdin', stdin), ('control', control)) if on]
        self._pumps = [asyncio.create_task(self._pump(c)) for c in chans]
        if hb: self._pumps.append(asyncio.create_task(self._watch_hb()))
        return self

    async def wait_for_ready(
        self,
        timeout:float=None, # Max seconds to wait (`None` waits indefinitely)
    ) -> None:
        "Wait for the kernel to be ready via JEP 65 `iopub_welcome` when supported, else `jupyter_client`'s probe loop."
        deadline = time.monotonic() + timeout if timeout is not None else None
        def _left():
            if deadline is None: return 1.0
            t = deadline - time.monotonic()
            if t <= 0: raise RuntimeError(f"Kernel didn't respond in {timeout} seconds")
            return min(t, 1.0)
        async def _get(ch):
            while True:
                try: return await ch.get_msg(timeout=_left())
                except Empty:
                    if not await self._async_is_alive(): raise RuntimeError("Kernel died before replying to kernel_info")
        msg = None
        while msg is None:
            self.kernel_info()
            try: msg = await self.iopub_channel.get_msg(timeout=_left())
            except Empty:
                if not await self._async_is_alive(): raise RuntimeError("Kernel died before replying to kernel_info")
        if msg['msg_type'] == 'iopub_welcome':
            mid = self.kernel_info()
            while (reply := await _get(self.shell_channel))['parent_header'].get('msg_id') != mid: pass
            self._handle_kernel_info_reply(reply)
            while not (msg['msg_type'] == 'status' and msg['parent_header'].get('msg_id') == mid and msg['content']['execution_state'] == 'idle'):
                msg = await _get(self.iopub_channel)
        else:
            while (reply := await _get(self.shell_channel))['msg_type'] != 'kernel_info_reply': pass
            self._handle_kernel_info_reply(reply)
            while True:
                try: await self.iopub_channel.get_msg(timeout=0.2)
                except Empty: break

    def send(
        self,
        msg:dict,    # Built Jupyter message dict (optional `'buffers'` list sent as extra frames)
        channel:str, # Target channel name (`'shell'`, `'control'`, `'stdin'`)
    ) -> None:
        "Transmit a built message dict on `channel`, raising `DeadKernelError` if the socket is closed."
        ch = getattr(self, f'{channel}_channel')
        try:
            if msg.get('buffers'): self.session.send(ch.socket, msg, buffers=msg['buffers'])
            else: ch.send(msg)
        except (AssertionError, OSError, ZMQError) as e: raise DeadKernelError(f"Kernel socket closed: {e}") from e

    def execute(
        self,
        code:str,                  # Code string to execute
        silent:bool=False,         # Suppress outputs and execution count increment
        store_history:bool=True,   # Record in kernel execution history
        user_expressions:dict=None,# `{name: expr}` map evaluated in kernel namespace
        allow_stdin:bool=None,     # Allow `input_request` on stdin (`None` uses client default)
        stop_on_error:bool=True,   # Abort queued requests on error
        msg_id:str=None,           # Explicit `msg_id` override
        metadata:dict=None,        # Optional message metadata dict
        subshell_id:str=None,      # Optional target subshell ID
        buffers:list=None,         # Optional trailing binary frames
    ) -> str:                      # `msg_id` of the sent `execute_request`
        "Send a fire-and-forget `execute_request` on shell and return its `msg_id`."
        self._check_alive()
        if user_expressions is None: user_expressions = {}
        if allow_stdin is None: allow_stdin = self.allow_stdin
        msg = self.session.msg("execute_request", dict(code=code, silent=silent, store_history=store_history,
            user_expressions=user_expressions, allow_stdin=allow_stdin, stop_on_error=stop_on_error), metadata=metadata)
        if buffers: msg["buffers"] = buffers
        if msg_id is not None: msg["header"]["msg_id"] = msg_id
        if subshell_id is not None: msg["header"]["subshell_id"] = subshell_id
        self.send(msg, 'shell')
        return msg["header"]["msg_id"]

    def stop_channels(self) -> None:
        "Fail pending waiters, close ZMQ channels, and cancel background pump tasks synchronously."
        if getattr(self, '_pumps', None): self.fail_waiters(RuntimeError("Channels stopped before reply"))
        super().stop_channels()
        for t in getattr(self, '_pumps', []): t.cancel()
        self._pumps = []

    async def astop_channels(self) -> None:
        "Fail pending waiters, cancel and await background pump tasks, then close ZMQ channels."
        if getattr(self, '_pumps', None): self.fail_waiters(RuntimeError("Channels stopped before reply"))
        for t in getattr(self, '_pumps', []):
            t.cancel()
            try: await t
            except asyncio.CancelledError: pass
        self._pumps = []
        super().stop_channels()


class ConKernelManager(AsyncKernelManager):
    "Drop-in `AsyncKernelManager` that creates `ConKernelClient` instances, accepts a direct `KernelSpec`, and defaults `transport_encryption='auto'`."
    client_class, client_factory = ConKernelClient, Type(ConKernelClient)

    def __init__(
        self, *args,
        kernel_spec=None, # Optional `KernelSpec` object bypassing kernelspec discovery
        **kwargs,         # Forwarded to `AsyncKernelManager`
    ):
        super().__init__(*args, **kwargs)
        if kernel_spec is not None: self._kernel_spec = kernel_spec

    @default('transport_encryption')
    def _transport_encryption_default(self): return 'auto'


def apply_session_patch() -> None:
    "Patch `Session.send` idempotently so sync ZMQ sends never starve parked async readers; called automatically by `ConKernelClient`."
    if hasattr(Session, '_orig_send'): return
    Session._orig_send = Session.send
    Session.send = _send
