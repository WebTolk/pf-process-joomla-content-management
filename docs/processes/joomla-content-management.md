# Joomla Content Management

The native graph starts at `intake`, branches into `interactive-brief`,
`accept-handoff` or `accept-schedule`, then joins at `bind-context`.
The shared path is `resolve-policy → prepare → review → stage →
precommit-verification → commit → readback → frontend-verification`.
Every failed stage can reach `compose-result` without claiming later checks ran.
Result delivery branches into `deliver-interactive`, `return-handoff` or
`record-occurrence`; all join at the final `finish` stage.

PF evaluates declared outcomes and deterministic evidence. The primary agent
evaluates the documented semantic preconditions; this pack does not claim PF
evaluates arbitrary JSON predicates or executes stage instructions automatically.
Decision gates require truthful reports for both successful and failed outcomes.
`run_completed` describes completion of this execution and delivery. The result's
domain status separately describes whether requested content changes succeeded.

## Inputs and policy

`request.schema.json` describes correlation, source, site, stable idempotency key,
authorization reference and outputs. Each output explicitly names a component,
section, create/update operation, requested state, immutable content reference/hash
and media references/hashes. Update requires a target ID; create cannot preserve
an unknown prior publication state. Empty media preserves existing media.

`profile.schema.json` supplies project bindings and inheritance.
`context.schema.json` is a checked projection of real PF context: Joomla platform,
subplatform parent mapping, selected packages/resources with versions/hashes,
available providers. It never grants access. Select component and transport knowledge
dynamically. A third-party component never inherits core com_content routes.

Use `tools/policy.py` to check contracts, compute effective rules and provenance,
select permitted transports per operation, identify agent/server media work and
calculate idempotency fingerprints. It does not fetch references, inspect images,
authenticate, assert live capabilities, execute writes or change PF stages. The
agent must verify these facts separately before attesting gates. Scheduling and
launching occurrences belong to ProcessForge. This package contains only validators,
policy resolution and a native process definition, with no local scheduler.

## Preparation, writes and verification

Prepare reviewed content and only the media operations owned by the agent.
Check actual bytes, dimensions, format, ratio, size, alt text and collision-free
paths. Server-owned transformations remain pending until independent readback.
Register component IDs promptly after creation. Pin payload/media/policy hashes
and prior revision in the review. A profile authorization must also be allowed by
the actual capsule and Joomla ACLs.

Use unpublished staging only if the component supports it. Existing published
entities retain their state until the approved commit; otherwise prepare a local
patch and verify the current revision before writing. Draft requests stay drafts.
No universal transaction or rollback is promised. Read independently after writes,
including uncertain responses, before retrying. Never switch write transports while
the previous outcome is unknown. Partial batches retain per-output state and evidence.

Readback compares stored fields, rendered/prepared data where relevant, relations,
media metadata and generated formats. Frontend checks verify appropriate public or
authorized preview rendering, shortcodes and URLs. A draft with no supported preview
may use an explicit documented `not_applicable` frontend check; it cannot claim a
public page was verified. Published output requires a passed frontend check.

## Result and retry

`delivery-result.json` uses `result.schema.json`: `succeeded`, `partial`, `blocked`
or `needs_input`; correlated source, all requested output IDs, actual states,
evidence hashes, effective-policy reference, knowledge provenance and retry advice.
`validate_result()` additionally compares output coverage/correlation with the request.
The validator is implemented in `tools/policy.py`. Each output has `write_state`:
`not_attempted`, `confirmed` or `uncertain`. An uncertain write requires `partial`
and `reconcile_first`. Requested draft/publish states normalize to `draft`/`published`.
Missing context/policy at rejected intake is reported as absent, never fabricated.

Idempotency binds site, request key and output to reviewed input, policy, component
bindings and resource fingerprints. Matching verified entries may be reconciled;
uncertain entries require reading the server first. Changed content/policy under the
same key is a conflict. The ledger is durable project evidence, not a global service.
Do not treat offline `already_verified` as proof that a live object still matches.

Only native PF transition, handoff and continuation operations update lifecycle.
Receiving coordinators validate the returned domain outcome before continuing a
parent process. A returned `partial` result must never become an automatic success.
