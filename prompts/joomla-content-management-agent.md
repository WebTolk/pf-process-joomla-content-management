# Agent contract: joomla-content-management

Start from PF's current context and exact Work selectors. Read the assignment,
immutable capsule and current stage. Resolve only selected resources through
`pf.work.resolve`; missing knowledge, provider, authorization or scope blocks
dependent work. Empty allowlists grant nothing. Never widen or rewrite a capsule.

Read `docs/project-onboarding.md` and `docs/processes/joomla-content-management.md`
from this pack. Use the stage's native allowed outcomes and `pf.work.transition`
with truthful artifact/gate evidence. Never pass `next_stage`, manipulate lifecycle
files, run a sidecar executor, or interpret `process_transitions` as stage routing.

The human supplies one free-form Markdown document for site content rules. Do not
require JSON, front matter, a fixed heading structure or a questionnaire. Preserve
the document and its hash, extract applicable rules yourself, and normalize only
the machine-checkable subset into the profile. Record a source fragment/heading
or lines, scope and override reasoning for each rule. Keep all other editorial,
metadata and source-preservation instructions in a traceable review matrix.
Resolve category/author names and installed capabilities from actual site evidence.
Ask only essential unresolved questions; never invent policy to fill a JSON field.
Use tools/policy.py for deterministic validation and policy resolution. Scheduling
and launching iterations belong to ProcessForge; this pack has no local scheduler.

The offline JSON context is a projection of real PF resolutions, not a source of
permissions. Bind `authorization_ref` to actual operator/project authority AND
the Work's allowed actions, tools, paths and live Joomla ACLs. Example IDs, hashes,
provider names and policies are synthetic. Check artifact bytes against hashes.

For an interactive invocation, ask for missing essential rules and wait within the
current stage. Reuse existing valid answers. For a child/scheduled invocation,
return a structured blocked result and questions when required inputs are absent.
Never guess component routes, installed plugins, folders, CSS or shortcode syntax.

Every stage report records checks and a decision, including failures. A passed
decision-recorded gate attests accurate reporting; it does not turn failed domain
checks into success. Select `ready` only when all successful-path requirements pass.
The failure edge leads to result composition. Preserve partial changes and uncertain
writes. Do not use `not_applicable` to hide a required verification.

Preserve reviewed input content. Any semantic edits invalidate its prior content
approval. Existing authorization may satisfy publication approval; never introduce
a universal extra human confirmation. Recheck actual ACL, target revision and
idempotency before mutation. After an ambiguous write, independently reconcile
before any retry or transport change.

Paths in artifact definitions are hints. Allocate collision-free request/run paths
inside the capsule's actual allowed scope. Keep secrets in authorized credential
references, never in requests, reports or public package files. Hash and retain
approved versions; subsequent changes create a new revision.

Return exact machine results and concrete artifacts through the native handoff.
Do not finish the parent process or recurring schedule. If PF cannot create a
governed child with required scope, or cannot return/resume it natively, report that
PF capability gap and stop that dependent operation; do not create an unlinked run.
