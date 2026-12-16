# Stage 3 Implementation Plan

## Benefit / cost overview

Ratings and bounded scopes come from each item's **Pareto** assessment below;
keep this overview aligned with those assessments. The groups are a qualitative
reading order, not measured ROI or implementation approval. Triggers, dependencies
and the Web UI / Telegram gate still apply.

| Backlog item | Benefit | Cost |
| --- | --- | --- |
| **High benefit / Medium cost — primary operational workflow** | | |
| [JSS-S3-15 — First UI journey with one supported transition](#15-workflow-ui-and-ui-specific-api-expansion) | High | Medium |
| **Medium benefit / Medium cost — targeted improvement** | | |
| [JSS-S3-05 — Reviewed replay set and one scoring correction](#5-vacancy-scoring-queues-reports-and-follow-up-policy) | Medium | Medium |
| **Medium benefit / High cost — coordinated history and recovery** | | |
| [JSS-S3-06 — Recoverable artifact content revisions](#6-approval-policy-application-payload-gates-and-artifact-lifecycle) | Medium | High |
| **Low benefit / Medium cost — defer until a concrete need** | | |
| [JSS-S3-07 — Structured interview feedback fields](#7-operational-entities-interviews-companies-contacts-and-salary-bands) | Low | Medium |
| [JSS-S3-08 — One time-window quality trend](#8-observability-and-strategy-feedback) | Low | Medium |
| [JSS-S3-14 — Read-only Telegram daily actions and reports](#14-telegram-companion-surface) | Low | Medium |
| **Unproven benefit / High cost — establish the bottleneck first** | | |
| [JSS-S3-11 — One supervised authenticated board workflow](#11-board-and-external-automation-decisions) | Unknown | High |

This document owns remaining work after the accepted Stage 1 / Stage 2 non-UI
scope. Implemented capabilities and accepted replacements belong in
[docs/capability-coverage.md](capability-coverage.md), not in closed backlog groups.
Group numbers remain stable for existing coverage references; omitted numbers
have no remaining work. Each active group has a stable item ID. Source IDs below
resolve to full filenames in the [canonical source index](capability-coverage.md#canonical-sources-audited).

## How To Use This Plan

1. Select the next triggered, bounded proposal below; Web UI group `15` is the
   next implementation focus. Listing an optional proposal does not authorize it.
2. Find its capability row in `docs/capability-coverage.md` and the referenced
   canonical design documents under `Job/job-search-skills/00-10`.
3. Read the local execution state described below. If it is absent or stale,
   reconstruct the necessary facts from code and observations; do not infer
   completion, prior test results or approval from missing records.
4. Before coding, specify the selected substep here: scope, prerequisites,
   affected contracts/settings, test scenarios, recovery and completion checks.
   Implement the smallest complete command/query/API slice; UI, skills and AI
   must not write SQLite directly.
5. Run changed-behavior and direct-consumer tests, plus applicable checks from
   [Rulebook](../../../RULEBOOK.md#13-test-rules). Distinguish isolated fixtures
   from live integrations and manual semantic checks from mechanical checks.
6. Update coverage and remove or narrow only the verified completed proposal in
   this plan. Keep unverified requirements and approved limitations explicit.
7. Record execution position and results locally under the shared record contract;
   supported operator behavior belongs in [user-guide.md](user-guide.md).

### Execution Records

Follow [Implementation Plans and Execution Records](../../../RULEBOOK.md#implementation-plans-and-execution-records).
For this plan the deterministic record root is
`tools/job-search-system/data/implementation/stage3-backlog/`:

- `state.md`: current step, plan revision, evidence, unmet checks, blockers,
  approval scope, uncertain operations, consumed budgets and the next action.
- `journal.md`: chronological intent, actions, results and conclusions.

Create records when resumable execution begins. They are Git-ignored durable
working data, not scratch or committed documentation. The local operator owns
access, backup, retention and transfer to another workstation; transfer these
records separately from Git when continuity is needed. Routine artifact cleanup
must preserve them. Do not copy current execution history into the Obsidian
implementation journal; existing source records remain historical evidence.
The external `Job/job-search-skills/00-10` documents own design intent.

## Scope Rules

- Stage 1 / Stage 2 non-UI are closed except for demonstrated regressions.
- Keep existing generic text intake as the fallback for new platforms; add a
  platform adapter only for a real repeated format it cannot handle.
- Keep current matching-rule projections unless concrete needs justify durable
  versioned rules; no new state store is required merely by this plan.
- Add UI-required API routes and contract tests before controls depend on them.
- Keep quality gates, content acceptance and external-action approval separate.
- Preserve confirmed and uncertain external-action history. Recomputing a result
  or restoring internal state never authorizes repeating an external action.
- No unattended submit/send/publish, authenticated scraping, cloud sync or remote
  multi-user deployment is authorized by this plan.
- Use [Bounded Improvement and Stopping Policy](../../../RULEBOOK.md#bounded-improvement-and-stopping-policy).
  Pareto ratings below are qualitative scope judgments, not measured ROI or
  delivery estimates. `Unknown` marks missing demand or cost evidence.

### Estimate Basis

Benefit means expected value for the current local, single-operator workflow,
not measured hiring conversion or time saved. Cost includes implementation,
direct-consumer tests, schema/data migration, failure recovery and maintenance.
Each rating names its smallest useful scope; it is not an estimate for every
optional proposal in that group. A broader scope needs a separate reassessment.

The engineering basis is the existing command/API, schema and test surface linked
below. Aggregate runtime observations belong in the local execution records;
they do not establish production demand or separate smoke data from real use.
An old runtime schema or absent tables must not be interpreted as zero feature
demand. No live platform access, paid model probes or workflow timing measurement
was needed or performed. Ratings do not approve implementation or change the
existing Web UI / Telegram order.

## Implementation Groups

### 5. Vacancy Scoring, Queues, Reports, And Follow-Up Policy

**ID:** JSS-S3-05

**Pareto:** Benefit: Medium — Cost: Medium. Scope: a reviewed-label replay set and
one demonstrated scoring correction, including suppression regressions. Reusing
the ranker is cheaper than building a new matching model, but collecting labels
and checking false positives/negatives makes this more than editing constants.
This estimates the value of making a targeted correction assessable; no actual
accuracy gain or suitable weight change has been established.

**Why:** Baseline scoring and dedupe are implemented. Their calibration and
follow-up policy need real false-positive, false-negative and outcome evidence.
The [ranker](../src/job_search/application/services/vacancy_ranking_service.py)
already emits dimensions, dealbreakers and reasons. The
[daily-action handler](../src/job_search/application/handlers/vacancy_handlers.py)
already suppresses `skip` and downgrades `low`; feedback labels are not a stored
command contract. A replay set can start with reviewed fixtures without a new
feedback database. FX with rate/period policy or cross-key vacancy merges are
separate High-cost changes because they add data provenance or migration risks;
follow-up policy adds state/time-boundary checks beyond ranking calibration.

**Proposal:** Choose only a triggered improvement:

- calibrate weights/thresholds after enough reviewed batches;
- strengthen negative-outcome policy if `skip` suppression and `low` downgrade
  still create noise;
- add smarter follow-up and `close-by-silence` after manual flows prove useful;
- add FX-aware compensation comparison if exact-currency matching is insufficient;
- improve dedupe after observed baseline failures;
- add ranking signals only for collected false positives/false negatives.

**Constraints:** Keep scoring deterministic and explainable. Preserve processed
suppression and explicit material-change review. No FX conversion is implied by
current same-currency comparisons.

**Trigger:** Reviewed batches demonstrate a specific failure or recurring manual
work that the selected proposal will address.

**Acceptance:** Reproduce that failure with isolated inputs, verify the selected
correction and direct consumers, and confirm unchanged candidate isolation,
processed suppression and absence of external actions. Leave unselected proposals
here; closing one substep does not close the whole group.

Source docs: `01`, `03`, `04`, `06`, `08`.

### 6. Approval Policy, Application Payload Gates, And Artifact Lifecycle

**ID:** JSS-S3-06

**Pareto:** Benefit: Medium — Cost: High. Scope: recoverable content revision
history for the artifact types that currently overwrite content. Benefit is
traceability of the exact reviewed/used bytes, not a new export format. Cost
includes DB/file consistency, existing artifact references, approval/usage and
quality consumers, migration/recovery and retention. A read-only lineage view
would be cheaper, but would not recover content already overwritten.

**Why:** More detailed artifact history or external proof may become necessary
when real publication/submission workflows exceed current records.
The [artifact repository](../src/job_search/infrastructure/repositories/artifact_repository.py)
stores content hash and a parent link, but initializes version to 1 and updates
content in place without retaining the prior bytes. Vacancy resume/final and
roast-report handlers use that update path. Existing approval and usage IDs
therefore do not provide a complete content revision history. Reusing those
links reduces discovery work, but preserving their meaning across revisions
requires coordinated changes. No measured operator delay from this limitation
has been established, so this is not rated High benefit.

**Proposal:** Add stronger versioning, status, lineage, diffing and history
inspection only for a demonstrated registry limitation. Add richer publication/
submission traceability only when manual board actions require concrete proof.

**Constraints:** Preserve approval separation and external-action history;
content acceptance or a quality result must never authorize send/publish/submit.
Any demonstrated permission or data-loss regression remains blocking maintenance;
it must not be deferred as optional full versioning work.

**Trigger:** A reviewed workflow cannot identify the accepted artifact version,
its derivation or the recorded external effect using current records.

**Acceptance:** The selected history/proof query is reproducible and links to the
correct candidate, artifact, approval and target. Tests reject stale or mismatched
permission and preserve required historical evidence.

Source docs: `04`, `05`, `08`.

### 7. Operational Entities: Interviews, Companies, Contacts, And Salary Bands

**ID:** JSS-S3-07

**Pareto:** Benefit: Low — Cost: Medium. Scope: a small set of structured interview
feedback/preparation fields once free-text notes prove insufficient. Existing
notes and touchpoint contact names cover the simpler workflow, so expected
incremental value is currently limited. A migration plus command/API/CLI and
query tests is a moderate change; normalized company/contact/salary entities
would be a separate High-cost scope with identity and backfill obligations.

**Why:** Interview rounds exist. Company names, touchpoint contact names and
parsed compensation currently cover the simpler CRM scenarios.
The [interview schema](../src/job_search/infrastructure/migrations/0014_interview_rounds.sql)
already has type, state, schedule, interviewer and notes. The
[touchpoint schema](../src/job_search/infrastructure/migrations/0008_touchpoints_and_reminders.sql)
already records contact name, channel, reply time and notes. No recurring
structured-field or cross-company/contact tracking need was demonstrated.
Low benefit is a current priority judgment, not a claim that CRM is never useful.

**Proposal:** Add interview evaluation/feedback, preparation links or panel
members when required. Normalize `companies`, `contacts` or `salary_bands` only
when repeated matching, analytics or reconciliation exceeds the current fields.

**Constraints:** Keep additions optional and event-driven. Do not create empty
CRM records merely because a vacancy exists; keep interview/application
lifecycles separate.

**Trigger:** Real interview or recruiter/company tracking cannot be represented
without repeated work or loss of consequential facts.

**Acceptance:** An isolated end-to-end example stores and queries the selected
facts through command/query/API boundaries, preserves existing records and
candidate isolation, and does not create unused companion entities.

Source docs: `03`, `06`, `07`.

### 8. Observability And Strategy Feedback

**ID:** JSS-S3-08

**Pareto:** Benefit: Low — Cost: Medium. Scope: one time-window quality trend
projection over existing gate timestamps/statuses. It needs no new outcome
entity, but query boundaries, API/CLI exposure, aggregation and missing-data
tests still need coordination. Additional conversion dashboards have limited
current value until attributed outcomes and stable channel/market labels exist.
Controlled resume comparisons would be a separate High-cost experiment/data
scope; they cannot be inferred from ordinary report counts.

**Why:** Richer comparisons need a stable taxonomy and enough observations;
existing report counts alone do not establish causal resume effectiveness.
The [report repository](../src/job_search/infrastructure/repositories/observability_repository.py)
already computes role/company/source conversion, follow-up, gate counts and
resume/position attribution. Consequently another summary chart largely
duplicates existing data; a time dimension is a concrete incremental slice.
Timestamped gate runs support that slice. Channel taxonomy and controlled
comparison identity do not exist as equivalent canonical report contracts.

**Proposal:** Add channel/market analysis after taxonomy stabilizes, quality
trends after gate history grows, or signal-based strategy reports after reviewed
batches/outcomes exist. Extend resume/position comparisons with time windows,
normalized response rates or controlled comparisons only when data permits.

**Constraints:** Canonical metrics remain deterministic. AI may summarize them,
but must not manufacture metrics, causality or missing outcomes.

**Trigger:** A concrete strategy decision needs a breakdown unavailable in the
current report and the necessary data has been recorded.

**Acceptance:** Verify the selected calculation against known outcomes and
independent expected totals, including unknown/missing data. Document its
limitations and confirm report queries do not mutate workflow state.

Source docs: `08`, `06`.

### 11. Board And External Automation Decisions

**ID:** JSS-S3-11

**Pareto:** Benefit: Unknown — Cost: High. Scope: one supervised authenticated
read or publish/update workflow on one selected board. Adapter/service reuse
does not supply credential/session handling, platform-specific access, partial
external-effect recovery or ongoing compatibility checks. Those costs exist
even before adding more platforms or unattended execution. Benefit remains
Unknown until a repeated manual operation and its actual bottleneck are named;
neither a target-platform access design nor time saved was established here.

**Why:** Board-specific reading, publishing and persisted profile variants are
not implemented and require a concrete target-platform workflow.
The [board service](../src/job_search/application/services/job_board_operations_service.py)
produces a manual checklist; copied-text adapters and supervised URL seeds are
already available. Approval/action/reconciliation records can be reused, but no
JSS authenticated board client or external executor is implemented. A persisted
profile variant alone can be a Medium-cost local artifact change; it is not a
reason to rate the authenticated workflow Medium. Verify access conditions for
the chosen board before proposing implementation; this assessment did not check
or approve live platform access.

**Proposal:** Decide separately whether authenticated reading or supervised
browser flows are justified. Add publish/update/refresh one platform at a time
only after manual flows stabilize. Add persisted resume/profile variants,
headline/summary variants and market wording harvest only when that flow needs
them. This applies to `hh.ru`, `LinkedIn` and later boards.

**Constraints:** Before implementation, define credentials handling, site terms/
rate-limit risks, approval boundaries, audit, failure recovery and uncertain
external-effect reconciliation. No unattended submit/publish/send is authorized.

**Trigger:** A repeated platform-specific operator workflow has a concrete
benefit and the owner approves its bounded access/action design.

**Acceptance:** Isolated failure/permission tests cover the chosen surface. Any
approved live check records exact target and outcome without hidden repeat
actions; unresolved effects block replay. Keep unselected platforms deferred.

Source docs: `01`, `04`, `05`, `06`, `07`.

### 14. Telegram Companion Surface

**ID:** JSS-S3-14

**Pareto:** Benefit: Low — Cost: Medium. Scope: read-only daily actions/report
access through the existing Telegram owner, with explicit mode/candidate context.
The incremental value is mobile convenience while skills already expose these
queries; no otherwise unmet mobile workflow was demonstrated. Existing transport,
allowlists and process management can be reused. Mutation confirmations are a
separate High-cost extension with payload binding, expiry, cancellation and
replay tests; the whole companion contract is not covered by the Medium rating.

**Why:** Telegram is a later inbox/control companion, not a second operational
workspace or owner of job-search state.
The existing [Telegram bridge](../../../telegram_agent_bot/telegram_agent_bridge.py)
has allowlists and fixed `/agent`, `/reset` and help/stats routing. It does not
implement JSS modes, candidate binding or prepared JSS confirmations. The
[JSS API](../src/job_search/interfaces/api/app.py) already exposes daily actions
and reports, so read-only reuse needs an adapter and context/output checks,
not another job-search backend. Keep the Web UI gate despite this reuse option.

**Proposal:** When resumed, prefer `telegram_agent_bot` and follow the canonical
[Telegram companion contract](telegram-companion-contract.md). That contract owns
mode commands, allowlisted capabilities, pending confirmations, runtime storage,
access control and output rules; do not maintain a second copy here.

**Constraints:** Follow its gate: deliver the first Web UI slice, or obtain an
explicit decision based on an operational need that cannot wait. Keep external
actions and external-action approvals out of Telegram v1. A separate bridge
requires evidence that reuse creates unsafe coupling.

**Trigger:** After the UI slice, a concrete mobile workflow remains unmet; or the
owner explicitly approves the contract's exception before the UI slice.

**Acceptance:** Verify the chosen commands, chat/user/candidate/payload scoping,
expiry/cancellation, mode isolation, allowlists and handler-only mutations.
Tests must prove that Telegram cannot bypass approval or external-action bounds.

Source docs: `01`, `06`; detailed owner linked above.

### 15. Workflow UI And UI-Specific API Expansion

**ID:** JSS-S3-15

**Pareto:** Benefit: High — Cost: Medium. Scope: the bounded journey below with
one already-supported explicit vacancy transition. It directly serves the
agreed primary operational workspace and reuses queue/detail/action handlers.
Cost still includes a new frontend, local same-origin serving/proxy choice,
candidate context, loading/error states and interaction/API tests. All minimum
controls plus advanced screens are a separate High-cost scope; Medium does not
claim to deliver the whole UI or demonstrate measured adoption/time savings.

**Why:** A local UI can expose the already implemented queues, reviews and
approvals. Advanced screens must not become prerequisites for the first useful
end-to-end journey.
The [API routes](../src/job_search/interfaces/api/app.py) already cover vacancy
list/detail, rank, daily actions, shortlist, stage and processed changes. This
supports the bounded journey without a new domain store. General vacancy flag
changes and a standalone application-state transition are not exposed as UI
commands; those controls need handlers and tests before use. The
[HTTP server](../src/job_search/interfaces/api/server.py) has no static UI serving
or CORS response layer, so a separate frontend origin is not ready to fetch it
without an explicit integration choice. Runtime schema readiness, backup and
fixture migration checks are prerequisites, not evidence supplied by UI mocks.

**Proposal:** Start with a local prototype over API-lite and a bounded journey:
read new/review vacancies and daily actions, inspect a vacancy, make an explicit
supported transition, then read the updated projection.

Minimum slice requirements:

- new/review vacancy queue;
- daily actions for follow-ups, reviews, interviews and reconciliation;
- quick manual transitions for vacancy stage/flags, application and touchpoint
  state; expose missing handlers/routes with contract tests before enabling the
  corresponding controls;
- queue/daily-action query projections.

Advanced requirements, retained for later bounded steps:

- full vacancy workspace and application board;
- vacancy/application/contact touchpoint timeline;
- reminder center and follow-up planner;
- reconciliation and interview-round screens;
- filters, bulk actions and saved views;
- artifact-usage drill-down by resume/message/application/touchpoint;
- candidate-source conflict review;
- artifact acceptance and external-action approval screens.

**Constraints:** Read/review/approve before external-action surfaces. UI calls
versioned API contracts, never repositories, SQLite or CLI. Keep loopback-only
unless a separate deployment/security design is approved. Select available UI
tooling for the first prototype when implementation begins. Keep the existing
canonical domain model.

**Trigger:** This is the next implementation focus; implementation still needs a
bounded selected step with API inventory, fixtures, recovery and checks.

**Acceptance:** Demonstrate the bounded journey against isolated API fixtures
and perform a manual interaction/accessibility/error-state review. Verify direct
API consumers and rejection of unauthorized mutations. Close each selected step
only after its criteria pass; keep unmet minimum and advanced requirements here
until delivered or explicitly rescoped by the owner.

Source docs: `02`, `03`, `04`, `05`, `06`, `07`, `08`.

## ChatGPT UI Handoff Guidance

ChatGPT UI live/spoken scenarios are deliberately not local skills or backend workflows by default.

Use ChatGPT UI for:

- audio mock interviews
- recruiter screen simulation
- executive interview simulation
- live behavioral drill
- spoken English practice for interviews
- spoken salary negotiation practice

Add repeatable handoff docs only if operator workflow needs stable links between local artifacts and conversation-only practice sessions.

## Not Planned By Default

- Multi-user remote deployment.
- Cloud synchronization.
- Background external sends or submits.
- Direct scraping of authenticated job boards.
- Replacing API-lite with a broader API-first platform before UI needs justify it.
- Unattended submit/publish/send unless separately approved.

## Artifact Retention Guidance

Runtime artifacts are Git-ignored working data, not disposable caches. Preserve
working candidate records, artifacts and confirmed or uncertain external-action
history independently of smoke/debug needs.

The canonical cleanup procedure and its deletion scope live in
[user-guide.md, Maintenance](user-guide.md#9-maintenance). Use that procedure only
for isolated test data; a reset database, old filename or lack of current manual
inspection does not establish that an artifact or its history can be discarded.

Keep the latest useful smoke sources, drafts and candidate folders for debugging,
and retain every dependency needed by the records and artifacts you keep.
