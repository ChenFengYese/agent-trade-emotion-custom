# Native Codex Theory Agent V2 E0 handoff

## Current run

- Run ID: `native-codex-e0-btcusdt-20260731T112457Z`
- Exact run root:
  `.runtime/theory-paper-v2/native-codex-cluster/native-codex-e0-btcusdt-20260731T112457Z`
- Manifest digest:
  `70144e3f597fca992c60bc6ccfcfc4afb07cb41ca24eea53a0edcc80ead874ff`
- Evidence class: `PRACTICAL_CODEX_CLUSTER_EXPERIMENT`
- Initial status: `READY_FOR_NATIVE_CODEX`
- Initial next sample: `96`
- Sample range: `96..127`, exactly 32 paired contexts
- Configured worker model: `gpt-5.6-sol`
- Configured reasoning effort: `medium`
- Calls per arm: `3`

The mutable status authority is the digest-verified `checkpoint.json` in the
exact run root. At the workspace checkpoint it is deliberately paused at
`completed_count=0`, `next_sample_index=96`, `status=READY_FOR_NATIVE_CODEX`;
context integrity and the event chain both verify as `PASS`.

The earlier pre-call run `native-codex-e0-btcusdt-20260731T110012Z` remains
preserved with zero Agent outputs and is superseded because its manifest did
not freeze the native model configuration. Run `...T111022Z` contains two
engineering-diagnostic pairs whose workers opened context files themselves;
that violates the final byte-injection protocol. Neither old run may be
resumed, copied into, or counted toward the authoritative 32-pair denominator.

The authoritative run was paused at the user's request before workspace
versioning. It was not stopped by a market, theory, schema, or checkpoint
failure and contains no partial sample.

## New-window startup

Use this exact request:

> 使用 $run-theory-agent-e0-experiment，从唯一权威 run
> native-codex-e0-btcusdt-20260731T112457Z 的已冻结 checkpoint 继续原生
> Codex 集群实验。不要读取或复用 T110012Z/T111022Z 的 worker 输出；持续运行
> 到 32 对收集和 practical E0 evaluation 完成，或出现真实外部阻断。

The controller must first read the root `AGENTS.md`, then the selected skill,
then run the skill's `verify` command. Conversation history is not authority.

## Boundary

This run compares native Single-Strong and blind three-role Codex workflows.
It deliberately does not claim machine-attested served-model equality or exact
token-budget equality. It cannot be relabeled as the abandoned strict
transport-attested run.

No automation, private account, paper order, live order, or real-funds
authority is included.
