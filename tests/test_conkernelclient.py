import asyncio, pytest
from queue import Empty
from jupyter_client.session import Session
from jupywire.ops import EvalError, parse_expr
from jupywire.route import DeadKernelError, JmsgQueues, OUTPUT_MSGS
from fastcore.nbio import msg2out, msgs2outs
from conkernelclient import iopub_streams, reconnect, run_kernel


def _mini_argv(): return ["ipymini", "-f", "{connection_file}"]


def test_core_routing_ops_and_proxies():
    async def run():
        async with run_kernel("ipymini", _mini_argv()) as (km, kc):
            qs = JmsgQueues(kc)
            # Concurrent replies + stop_on_error behavior
            ra, rb = await asyncio.gather(kc.reply("x = 2"), kc.reply("y = 3"))
            assert ra["parent_header"]["msg_id"] != rb["parent_header"]["msg_id"]
            o1, o2, o3 = await asyncio.gather(*[kc.exec_outs(c, stop_on_error=False) for c in ("z = 6*7", "1/0", "z")])
            assert o1 == [] and o2[0]["ename"] == "ZeroDivisionError" and o3[0]["data"]["text/plain"] == "42"

            # exec_drain, iopub_flush, streams, msgs2outs
            kc.execute('print("junk")')
            await kc.iopub_flush()
            with pytest.raises(Empty): await qs.get("iopub", timeout=0.1)
            rep, msgs = await kc.exec_drain('print("hi"); 42')
            assert rep["content"]["status"] == "ok"
            assert len(iopub_streams(msgs, "stdout")) == 1
            outs = msgs2outs(msgs)
            assert outs[0]["text"] == "hi\n" and outs[1]["data"]["text/plain"] == "42"

            # run() streaming + eval_expr / user_exprs / eval / xpush / xenv
            ot = [msg2out(m)["output_type"] async for m in kc.run("print('a'); 7") if m["msg_type"] in OUTPUT_MSGS]
            assert ot == ["stream", "execute_result"]
            await kc.exec_ok("v = [1, 'a', {'b': 2}]")
            assert await kc.eval_expr("v") == [1, "a", {"b": 2}]
            cts = await kc.user_exprs({"a": "v[0]", "b": "len(v)"})
            assert parse_expr(cts["user_expressions"]["a"]["data"]["text/plain"]) == 1
            with pytest.raises(EvalError): await kc.eval_expr("nope_undefined")
            await kc.reply("def add(a, b): return a + b")
            assert await kc.eval("add", a=10, b=20) == 30
            kc.xpush(pushed_val=9, sidecar_=False)
            assert await kc.retr("pushed_val", sidecar_=False) == 9
            kc.xenv(CKC_ENV_TEST="ok")
            assert await kc.eval('__os.environ["CKC_ENV_TEST"]', call_=False) == "ok"

            # Generic requests, proxies, stdin, reconnect
            assert (await kc.shell_request("kernel_info_request"))["header"]["msg_type"] == "kernel_info_reply"
            assert (await kc.ctl.kernel_info())["header"]["msg_type"] == "kernel_info_reply"
            assert "print" in (await kc.complete("pri"))[0]
            assert await kc.check("for i in range(3):") == ("incomplete", "    ")

            fut = asyncio.ensure_future(kc.reply("ans = input('name? ')", timeout=10, allow_stdin=True))
            req = await qs.get("stdin", timeout=10)
            assert req["header"]["msg_type"] == "input_request"
            await kc.input_reply("jeremy")
            assert (await fut)["content"]["status"] == "ok"
            assert await kc.eval_expr("ans") == "jeremy"

            kc = await reconnect(km, kc)
            with pytest.raises(EvalError): await kc.eval_expr("ans")

            # Kernel death via SIGKILL fails pending waiter with DeadKernelError
            w = kc.reply("import os, signal; os.kill(os.getpid(), signal.SIGKILL)", timeout=30)
            with pytest.raises(DeadKernelError): await w
            await kc.astop_channels()
    asyncio.run(run())


def test_ready_during_other_client_traffic():
    async def run():
        async with run_kernel() as (km, kc):
            peer = km.client(session=Session(key=km.session.key))
            qs = JmsgQueues(peer)
            try:
                with pytest.raises(RuntimeError): await peer.request("kernel_info_request", timeout=1)
                async with asyncio.timeout(3), asyncio.TaskGroup() as group:
                    ready = group.create_task(peer.start_channels())
                    while not ready.done(): await kc.cmd.kernel_info()
                assert (await peer.reply("1 + 1", timeout=5))["content"]["status"] == "ok"
                assert (await qs.jmsg_for("execute_result", queue="iopub", timeout=1))["content"]["data"]["text/plain"] == "2"
            finally: await peer.astop_channels()
    asyncio.run(run())
