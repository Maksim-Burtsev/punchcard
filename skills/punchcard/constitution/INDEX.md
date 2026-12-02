# Constitution Router (`INDEX.md`)

**Hard rule — read before citing:** This file is a router, never a rulebook. It lists principle IDs, titles, diff-observable triggers, and chapter files only; every `Unless` clause (3–5 exemptions per principle) lives solely in its chapter file. **Never ground or cite a principle without opening its chapter file and reading its full `Finding` and `Unless` in this review.** Before keeping any candidate in your judge notes, record an internal line `Unless checked: <principle> — <which exemptions checked and why none applies>` (never rendered in the final review).

## 01. Complexity and Module Design — `01-complexity-and-module-design.md`

| ID | Title | Diff-observable trigger |
|---|---|---|
| 1.1 | Require each new module boundary to hide a nameable secret | New class/package/layer whose methods mirror storage or underlying layer, or caller reaching past an existing boundary into internals |
| 1.2 | Flag over-decomposition as hard as under-decomposition | Pass-through methods, single-caller wrappers/facades, parameter threaded unread, lockstep parallel hierarchy, or refactor splitting cohesive logic |
| 1.3 | Trigger decomposition findings on measured load, never on length | Deep nesting (>3), ~10+ decision points, ~7+ live variables/collaborators, or mixed abstraction levels in one sequence (never raw line count) |
| 1.4 | Treat duplicated knowledge as a defect on sight | Same rule, format, invariant, magic value, protocol step, or encoding duplicated in a second/third place, or forked/vendored module |
| 1.5 | Keep the complexity on the implementer's side of the interface | New required parameter module could default, mandatory call ordering, repeated caller pre/post-processing, or decision punted to callers |
| 1.6 | Refuse structural degradation bought with unmeasured performance | Inlining, denormalizing, caching, hoisting across a boundary, or flattening abstraction justified by speed with no profile/benchmark |
| 1.7 | Conform to how this codebase already solves this class of problem | Diff introduces a second wiring style, mechanism, or convention alongside an existing working house pattern |

## 02. Naming, Readability and Reader Load — `02-readability-and-reader-load.md`

| ID | Title | Diff-observable trigger |
|---|---|---|
| 2.1 | Reject any name or signature that contradicts what the body does | Query that mutates, predicate with side effects, plural returning one item, getter doing IO, stale algorithm name, or near-twin identifiers |
| 2.2 | Report confusion always; pin it to a cause before deciding whether it blocks | Diff cannot be traced without reading callee bodies; pin to exact lying name, hidden effect, abstraction jump, chunk overload, or hidden hop |
| 2.3 | Keep one concept to one name and one vocabulary across the codebase | Second name/mold for an existing concept, non-domain term in domain layer, or partial rename leaving old call sites behind |
| 2.4 | Treat deviation from the local idiom for a standard operation as a bug signal | Standard operation (iteration, null check, cleanup, error propagation, path/string building) or one half of a pair written unlike siblings |
| 2.5 | Carry each fact in the most durable carrier available: type, then name, then comment | Permissive signature with constraints only in prose, public surface missing non-signature contract, line-narrating comments, or stale comment |
| 2.6 | Count the navigation the diff charges the reader | Multi-file indirection hops without discovery path (callbacks, reflection, string dispatch, ambient config) or unverified parallel declarations |

## 03. Dependencies, Boundaries and Coupling — `03-dependencies-boundaries-coupling.md`

| ID | Title | Diff-observable trigger |
|---|---|---|
| 3.1 | Point every new dependency edge from volatile detail toward stable policy, and never let it return | Policy/domain imports ORM/HTTP/SDK/framework types, lower layer branches on caller identity, new import cycle, or widened visibility for an import |
| 3.2 | Make indirection pay rent: a seam needs a consumer that already exists, not a forecast | New interface with one impl, factory with one product, 1:1 forwarding wrapper, single-value knob, or seam justified only by non-substituting test |
| 3.3 | Hand collaborators in; treat anything the code reaches for by itself as an undeclared dependency | Non-boundary code reading singletons, service locators, globals, env/config, clock, random, self-instantiated collaborators, or 2+ level train wrecks |
| 3.4 | Weaken the kind of agreement two parts share as the distance between them grows | Magic values, positional conventions, init-order coupling, timing coupling, or replicated algorithms spanning a module/deployable/repo boundary |
| 3.5 | Let a boundary carry only what its consumer reads, in a shape the consumer's side owns | Cross-boundary payload/signature passing unread fields, entity graphs, internal collections, schema-coupled DTOs, or interface widened for one caller |
| 3.6 | Publish a contract at every boundary, and count observable behavior as part of it | Cross-module surface leaving ownership/absence/failure implicit, or diff shifting undocumented observable behavior (order, defaults, error text) |
| 3.7 | Treat a process boundary as the most expensive coupling available, and refuse a split as proof of decoupling | New separately deployed unit sharing a DB/schema/entity lib/release train/sync hop, cross-schema read/write, or local join turned remote fetch |

## 04. Domain Model and Types That Constrain — `04-domain-model-and-types.md`

| ID | Title | Diff-observable trigger |
|---|---|---|
| 4.1 | Give a type only to a distinction the application behaves differently on | New wrapper, subclass, enum arm, hierarchy, or rich domain/mapper layer enforcing no invariant and immediately unwrapped to primitive |
| 4.2 | Move a rule the callers keep re-checking into the type that owns the value | Second/third call site re-checking raw primitive range, format, non-emptiness, normalization, or qualifier instead of a constrained value type |
| 4.3 | Make construction the enforcement point, and enforce the whole concept | Two-phase init, required fields set later, separate currency/unit/tenant/tz parameters, or malformed input silently clamped/repaired on construction |
| 4.4 | Leave exactly one door to state an invariant depends on | Getter returning mutable internal collection/buffer/child, storing caller's mutable ref, generic setter bypassing named domain transitions |
| 4.5 | Keep the rule beside the data it constrains, and judge anemia against the model that exists | Handler/job/template pulling multiple fields off a domain object to compute eligibility/pricing/status that the owning object can answer |
| 4.6 | Name the concept the branches keep spelling out | Extra branch, boolean flag, magic sentinel (`null`, `-1`, `"unknown"`), or scattered "may this happen" guard duplicating sibling guards |

## 05. Data, State and Consistency — `05-data-state-consistency.md`

| ID | Title | Diff-observable trigger |
|---|---|---|
| 5.1 | Give every fact one authoritative home and make every other copy openly derived | Writing same fact to cache/denormalized column/second store without authority/refresh/staleness contract, dual writes, or non-replayable derivation |
| 5.2 | Let exactly one component write a store, and route every other access through its interface | Cross-schema reads/writes/joins/ORM mappings against foreign tables, or workflow/retry/lock state stored on a business entity row |
| 5.3 | Make the store refuse the second concurrent writer, and never let a clock decide | Read-check-write without DB constraint/atomic op/conditional version write, partial version check, or timestamp/LWW/assumed-valid lease resolution |
| 5.4 | State the consistency boundary the change assumes, and ship the failure story when it is eventual | Write crossing two stores/services without invariant classification, retry/reconciliation/escalation, or splitting a local transaction without a driver |
| 5.5 | Treat storage shape, domain shape and published contract as three shapes when they must diverge | Outbound DTO/event generated directly from DB entity table, or storage/ORM type leaking above adapter where shapes diverge or cross external boundary |
| 5.6 | Change stored and transmitted shapes assuming old and new code run at the same instant | In-place column drop/repurpose, field meaning change under same name, edited old migration, or destructive rewrite without expand-migrate-contract |

## 06. Failure, Errors and Resilience — `06-failure-errors-resilience.md`

| ID | Title | Diff-observable trigger |
|---|---|---|
| 6.1 | Report failure where it is detected, decide policy where the context is | Log-and-continue, empty catch, discarded error return, lower layer exiting/choosing UX outcome, or callee-mechanism error leaked across boundary |
| 6.2 | Make failure crossing a boundary explicit, and type domain failures apart from technical faults | Error branch returning value indistinguishable from success (`0`, `[]`, `null`), domain outcome using generic infra error, or missing unknown state on remote call |
| 6.3 | Hold the diff to the codebase's one error-handling strategy | Local try/catch or bespoke retry contradicting surrounding propagation/shared-client error convention without a stated migration |
| 6.4 | Bound every wait that leaves the process, and define what the caller does when it expires | Socket/HTTP/RPC/DB/pool/lock/queue wait with missing or hidden-infinite vendor timeout, or timeout lacking defined expiry behavior |
| 6.5 | Ship the bound with anything the change lets grow with traffic | Unbounded query/collection/response without caller limit, or new table/cache/map/temp file/log added without eviction/retention/pagination |
| 6.6 | Let no retry land without an idempotency story and a bound | Retry/poll/redelivery over observable write/charge/email without end-to-end idempotency, or unbounded/no-backoff/no-jitter retry loop |
| 6.7 | Design what happens when the dependency is down, and never serve a degraded answer as a fresh one | Dependency-failure branch silently serving stale/empty/default data as fresh, or new consumer sharing critical pool/queue/hot row |
| 6.8 | Treat a failure path with no evidence and no outside signal as broken | Fallback/degraded/failover/compensating path with zero tests/exercise, or new job/consumer lacking honest health signal or correlation/error sink |

## 07. Security and Trust Boundaries — `07-security-trust-boundaries.md`

| ID | Title | Diff-observable trigger |
|---|---|---|
| 7.1 | Parse untrusted input once at the edge of its trust region into a value that carries its proof | External input traveling as raw primitives/maps with scattered checks, unlocated "already validated" claim, or expensive parse before size/origin gate |
| 7.2 | Re-establish trust for anything that left the system's control and came back | Auth/price/quota/tenant derived from client-round-tripped field/cookie/URL/token claim, partial-model read-modify-write dropping unknown fields, or silent default on bad consumed field |
| 7.3 | Put enforcement at the resource, with per-request end-user context | Auth check separated from guarded act (bypassable path or TOCTOU window), comment claiming upstream auth, caller-trusted subject id, or enlarged TCB |
| 7.4 | Make every claimed security property enforceable at one locatable place | Per-call-site escaping, string-concatenated query/markup, copy-pasted auth checks, scattered escape hatches, or universal claim backed only by tests |
| 7.5 | Design the failure path of every security decision, and state its posture | Error branch around auth/revocation/credentials/policy/quota swallowing exceptions, defaulting to allow, treating lookup error as empty deny list, or unstated posture |
| 7.6 | Treat the failure output and the stored record as attack surface | Rejected input echoed into logs/errors/responses, whole object logged, malformed input silently scrubbed/repaired, or privileged action/PII lacking audit/owner/erasure |
| 7.7 | Hold configuration and defaults to the same bar as the code | Security resting on unverified framework/container/IAM/toggle default, test asserting constant instead of effect, one-off patch, or missing version floor |

## 08. Tests as Evidence — `08-tests-as-evidence.md`

| ID | Title | Diff-observable trigger |
|---|---|---|
| 8.1 | Require a test that fails without the change, and a bug fix to carry the smallest reproducing case | Behavioral change or bug fix with no automated test that goes red on revert, or only manual/E2E evidence for a localized logic bug |
| 8.2 | Assert observable results through the public protocol, never the internal steps taken | Test reading private state, casting concrete types, asserting internal call counts/order, or vacuous assertions (`not null`, no exception) |
| 8.3 | Refuse production surface whose only reason to exist is a test | Widened visibility (`private` -> `public`), test-only accessor/setter/env branch, or interface/factory added over in-process collaborator solely for tests |
| 8.4 | Double only what the outside world can observe, and put the feature's evidence at the right level | Mock/stub for owned in-process collaborator, owned DB, or unowned third-party type; missing outside-in test for feature or slow infra tests for local logic |
| 8.5 | Read an awkward test as a report on the production code, and fix the production code | Heavy stub chains, wall of expectations, test recreating ambient clock/global/env/singleton, or production unit mixing decision logic with I/O |
| 8.6 | Sabotage the green suite before accepting it | Test still passes against hard-coded/degenerate impl: expected value computed by mirrored production logic, reused constant masking swaps, or missing boundary value |
| 8.7 | Review test code at production rigor: one named behavior, no logic, a failure that locates the fault | Multi-behavior test, loops/branches/computed expectations inside test body, sleeps for sync, shared mutable fixture state, or order-dependent test |
| 8.8 | Scrutinize test edits harder than production edits | Deleted test, removed case, skipped/commented test, or weakened assertion in the same diff as a production change |

## 09. Change, Refactoring and Legacy — `09-change-refactoring-legacy.md`

| ID | Title | Diff-observable trigger |
|---|---|---|
| 9.1 | Read where the diff landed as evidence about the boundaries | One rule/field edited in lockstep across multiple modules/switches/hierarchies, or repeated special-case patches piling onto one file |
| 9.2 | Keep one hat per edit: restructuring and behavior change never share a diff | Move/rename/extract/reshape bundled with a behavior edit, changed comparison, swapped default, or weakened test in the same diff |
| 9.3 | Demand behavior evidence that existed and passed before a behavior-preserving rework | Behavior-preserving refactor with no pre-existing passing tests covering the touched behavior (tests added after rework don't close it) |
| 9.4 | Grant the legacy exception only to a diff that is actually bringing the code under test, and book the scar | Legacy testability seam added on new/already-tested code, undeclared seam without follow-up, reflection into privates, or new untested behavior sprouted in host |
| 9.5 | Require a large restructuring to arrive as small, individually releasable, individually revertible steps | Wholesale swap/in-place representation rewrite that cannot release or revert independently and lacks a production rollback story |
| 9.6 | Give every migration, toggle and parallel path a named owner, a removal plan and an end | Live old+new path, feature flag, deprecated function, compatibility shim, or half-migrated convention with no named owner or removal condition |
| 9.7 | Make every deliberate shortcut say so out loud | Knowingly bolted special case, unmerged copy, deferred split, or empty `TODO: fix later` left undocumented without stating trade-off and fix condition |

## 10. Architecture at Scale and Distribution — `10-architecture-distribution.md`

| ID | Title | Diff-observable trigger |
|---|---|---|
| 10.1 | Price the review by what it costs to undo this change, not by how many lines it touches | Small diff establishing a one-way door (ownership, wire/stored format, cross-team signature, deep vendor lock-in), or blocking note on locally reversible cold code |
| 10.2 | Make a structural change state what it gives up, and where the reason will still be readable | Structural pick (sync/async, split/keep, cache/recompute) listing only benefits, false A-or-B framing, or cross-codebase rule rationale left only in PR thread |
| 10.3 | Keep the burden of proof on the new process boundary, and name the driver that pays for it | New deployable unit or local-to-remote call with no named driver, local join turned remote fetch, sync chain, or incoherent "other" remainder |
| 10.4 | Check claimed independence against the operational dependency set, not the diagram | Claimed independently deployable component sharing DB/schema, shared entity library, lockstep release train, or blocking sync hop |
| 10.5 | License shared code across a deployment boundary by how slowly it changes, and pin it by version | Shared library/canonical model carrying volatile domain rules across deployables, flag added for one caller, or unpinned floating version |
| 10.6 | Give a workflow that spans services a named owner for its state, and choose the coordination style deliberately | Multi-service workflow with unowned transient state, unexamined sync+atomic+orchestrated default, choreographed error sprawl, or racing notification/data channels |
| 10.7 | When one capability's changelist touches most of the fleet, review the boundaries instead of the pieces | Single feature requiring coordinated edits across most services/modules or multiple teams/silos, or new seam straddling different owners |
| 10.8 | Turn a boundary rule you would otherwise police by eye into a check the build runs | Repeatedly hand-policed import/layer/cycle/size/budget rule left unenforced in build, or single-concern check missing combined regression risk |

## 11. The Review Act Itself — `11-the-review-act.md`

| ID | Title | Diff-observable trigger |
|---|---|---|
| 11.1 | Set rigor by consequence, never by diff size | Casual review of small high-consequence config/default/trust/concurrency edit (incl. tests/CI/infra), or heavy design block on cold low-stakes code |
| 11.2 | Classify the claim before pricing the evidence that closes it | Existential claim missing automated test, universal claim relying on tests alone without structural enforcement, performance/compat claim lacking measurement, or unfalsifiable claim |
| 11.3 | Make every finding concrete, located and labeled with its mode | Unlocated/vague objection, preference framed as defect, or unlabeled finding failing to separate blocker from non-blocking note |
| 11.4 | Read the version history as evidence, not just the diff | Repeated fixes in same region signaling design defect, rising file complexity trend, unexpected co-change pair, or missing historical co-change partner |
| 11.5 | Require a bug fix to run from symptom to fault, then sweep the siblings | Special-case guard keyed to reported input/symptom at caller instead of fault origin, un-swept sibling copies, or unlabeled containment |
| 11.6 | Move a rule into the build the second time it is enforced by hand | Mechanical checkable rule caught manually a second time without adding a build check, or unexplained linter/compiler suppression added in diff |
| 11.7 | Refuse to treat an unreadable change set as reviewed | Mixed restructuring + behavior, bundled unrelated concerns, or giant unreviewable dump that cannot stand/release/revert alone |
| 11.8 | Record the debt an approval rests on; never let it pass silently | Approval resting on precedent/deadline/out-of-scope shortcut without recording it, or new catch-all module (`util`, `common`, `misc`, `shared`, `core`) |
