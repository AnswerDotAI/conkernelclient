# Release notes

<!-- do not remove -->

## 0.0.28

### New Features

- Expose subshell controls and cancel channel readers before closing sockets ([#26](https://github.com/AnswerDotAI/conkernelclient/pull/26)), thanks to [@jph00](https://github.com/jph00)


## 0.0.27

### Bug Fixes

- Preserve message callbacks registered before kernel startup ([#25](https://github.com/AnswerDotAI/conkernelclient/pull/25)), thanks to [@jph00](https://github.com/jph00)


## 0.0.26

### Bug Fixes

- Keep execution request IDs consistent across message fields ([#24](https://github.com/AnswerDotAI/conkernelclient/pull/24)), thanks to [@jph00](https://github.com/jph00)


## 0.0.25

### Bug Fixes

- Let kernel clients finish connecting while other clients publish output ([#23](https://github.com/AnswerDotAI/conkernelclient/pull/23)), thanks to [@jph00](https://github.com/jph00)


## 0.0.24

### New Features

- Remove unused ipyfuncs dev dependency and _pre_ipy hook ([#21](https://github.com/AnswerDotAI/conkernelclient/pull/21)), thanks to [@jph00](https://github.com/jph00)

### Bug Fixes

- Clean up failed kernel starts ([#22](https://github.com/AnswerDotAI/conkernelclient/pull/22)), thanks to [@jph00](https://github.com/jph00)


## 0.0.23

### Bugs Squashed

- Rename ConKernelClient.`_route` to `_deliver` to avoid confusion with the user-supplied route handler ([#20](https://github.com/AnswerDotAI/conkernelclient/issues/20))


## 0.0.22

### Bugs Squashed

- Rename eval kwargs to trailing-underscore form and route helper calls through the sidecar with `sidecar_` opt-out ([#19](https://github.com/AnswerDotAI/conkernelclient/issues/19))


## 0.0.21

### New Features

- Migrate `exec_drain` and the run lessons to the streaming run() ([#18](https://github.com/AnswerDotAI/conkernelclient/pull/18)), thanks to [@jph00](https://github.com/jph00)


## 0.0.20

### New Features

- Rebuild client on jupywire.route: router pumps per channel, reply/run/request seams, and synthesized dead status for kernel death ([#17](https://github.com/AnswerDotAI/conkernelclient/issues/17))


## 0.0.19

### New Features

- Allow ConKernelManager and `run_kernel` to accept an explicit kernel argv/KernelSpec, bypassing installed kernelspec discovery ([#16](https://github.com/AnswerDotAI/conkernelclient/issues/16))


## 0.0.18

### New Features

- Remove priority param from reply() ([#15](https://github.com/AnswerDotAI/conkernelclient/issues/15))
- use jupywire ([#14](https://github.com/AnswerDotAI/conkernelclient/issues/14))


## 0.0.17

### New Features

- Integrate jupywire EvalOps for kernel-side eval/call helpers, add reply() and `_pre_ipy` ([#13](https://github.com/AnswerDotAI/conkernelclient/issues/13))
- Add deterministic `wait_for_ready` and async `astop_channels` ([#12](https://github.com/AnswerDotAI/conkernelclient/issues/12))


## 0.0.16

### New Features

- Add CurveZMQ transport encryption support: encode curve keys as bytes and default `transport_encryption` to 'auto' ([#11](https://github.com/AnswerDotAI/conkernelclient/issues/11))


## 0.0.14

### New Features

- Add metadata param to `shell_request` for message-level metadata passthrough ([#10](https://github.com/AnswerDotAI/conkernelclient/issues/10))


## 0.0.13

### New Features

- Add ops module with iopub collection, execute composites, generic requests, DAP proxy, and lifecycle helpers; make Session.send patch lazy via `apply_session_patch` ([#9](https://github.com/AnswerDotAI/conkernelclient/issues/9))


## 0.0.12

- Fix timeout/race zmq bug


## 0.0.11

### New Features

- Remove 'Orphan reply' warning ([#7](https://github.com/AnswerDotAI/conkernelclient/issues/7))


## 0.0.10

### New Features

- Add DeadKernelError for ZMQ socket failures with targeted exception handling ([#6](https://github.com/AnswerDotAI/conkernelclient/issues/6))


## 0.0.9

### New Features

- Fix concurrent execute races: fail-fast on channel stop/kernel death, abort pending on kernel error, add `stop_on_error` support ([#5](https://github.com/AnswerDotAI/conkernelclient/issues/5))


## 0.0.7

### New Features

- Add `stdin_send` ([#4](https://github.com/AnswerDotAI/conkernelclient/issues/4))


## 0.0.5

### Bugs Squashed

- Fix race conditions in channel start/stop and add reader error logging ([#3](https://github.com/AnswerDotAI/conkernelclient/issues/3))


## 0.0.4

### New Features

- Ensure shell reader task is fully started before returning from `start_channels` ([#2](https://github.com/AnswerDotAI/conkernelclient/issues/2))


## 0.0.3

- Add readme


## 0.0.2

### New Features

- Remove subshell stuff ([#1](https://github.com/AnswerDotAI/conkernelclient/issues/1))


## 0.0.1

- Init release
