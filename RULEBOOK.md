# Rulebook

This rulebook captures the operational and security conventions used in this project so they can be reused when building other tools.

## Purpose

Use this document as the repository-wide default for local software, automations, skills, daemons, schedulers, and other reusable engineering workflows.

The goal is to standardize:

- secure handling of secrets
- project-local runtime data and logs
- safe command and operator-surface execution
- reproducible local service setup
- test expectations before changes ship

## Document Roles

Keep documentation split by responsibility:

- `RULEBOOK.md`: cross-project engineering policy, security rules, daemon/runtime conventions, shared architecture guidance
- [CODE_CONVENTIONS.md](./CODE_CONVENTIONS.md): Python coding conventions, source guidance and size-review signals
- `<project>/AGENTS.md`: project-specific coding-agent contract, boundaries, and local checklists
- `<project>/README.md`: operator-facing setup, config, commands, runtime behavior, and troubleshooting

### Source of Truth

- put a rule in only one primary place unless a short pointer is needed elsewhere
- prefer links to duplication when a project follows a repository-wide rule
- for each major rule family, keep exactly one canonical documentation owner and make every other file point to it instead of restating the same contract in full
- for any operational fact such as route decisions, chosen engines, selected inputs, or resolved config, define one canonical producer and treat every other layer as a consumer of that fact
- when a workflow produces both a machine-readable payload and one or more human-readable derived artifacts, designate exactly one of them as the canonical source of truth and treat the others as derived views rather than parallel primary artifacts
- when a workflow depends on canonical labels, headings, section names, statuses, field names, or other repeated identifiers, keep those literals in one machine-readable schema, manifest, or config owner and make every other layer reference that owner instead of duplicating the same strings by hand
- when code, tests, templates, or workflow helpers need rendered schema-owned identifiers, resolve them through the owning schema loader, generated constants, or manifest accessors instead of hardcoding the rendered strings outside the owner
- treat local renaming, translation, or stylistic rewriting of schema-owned identifiers as a contract change rather than as ordinary content editing; update the canonical owner first, then update every consumer as one explicit migration
- when a repository-managed tool or skill is installed or copied into a runtime location such as `~/.codex/skills`, treat the repository copy as the only editable owner and the installed/runtime copy as a derived artifact
- do not edit the installed/runtime copy directly; change the repository copy and then refresh the installed copy through the canonical install or sync path

### Runtime and Dependency Version Ownership

- declare interpreter compatibility, dependency ranges, approved pins, and artifact hashes in their owning machine-readable config, package metadata, manifest, or lockfile; reuse existing owners instead of creating parallel version catalogs
- keep shared interpreter-selection policy and resolution under one domain-agnostic owner; project-specific dependency requirements remain with their projects and constrain the shared selection
- code, installers, wrappers, and contract tests must consume those owners rather than repeat the current interpreter minor version, versioned package-manager prefix, or dependency pin as editable policy
- use established package-manager compatibility checks for dependency metadata and binary artifacts; a matching interpreter version or successful import alone does not establish full runtime compatibility
- resolve an interpreter from explicit operator overrides, local config, and available installations in a documented order; validate implementation, version requirements, architecture, and required runtime capabilities; an invalid explicit override must fail clearly instead of silently choosing another interpreter
- keep bootstrap discovery small and independent of application dependencies; report a missing bootstrap capability clearly rather than downloading packages or changing the system implicitly
- select or change the interpreter backing an installed service or persistent environment during an explicit install or upgrade operation; generated service launchers must use the validated interpreter or environment path instead of choosing a different Python from ambient PATH on each scheduled run
- record the effective interpreter path, version, architecture, and dependency-input identity as generated installation evidence; exact versions and versioned paths are valid observations in generated artifacts, not additional editable policy
- before replacing a working runtime, validate the proposed interpreter and dependency set; when the Python minor version, architecture, or ABI changes, recreate the environment from its dependency owner and verify it before completing deployment; retain recoverability without changing canonical data or secrets
- preserve reviewed dependency pins, hashes, and offline-install contracts; removing version literals from code does not authorize dependency upgrades, relabeling incompatible binaries, or changing upstream compatibility metadata
- contract tests must read current policy from its owner; explicit version literals remain appropriate for labeled historical evidence, boundary fixtures, and compatibility regression cases that do not define a second current-version policy
- in ordinary setup and operator documentation, state the language major version or a verified minimum requirement and link to the owning dependency contract; keep current minor and patch versions in manifests and generated diagnostics; retain exact versions and hashes in audit, provenance, and reproducibility records when needed to identify the reviewed artifact

### README Config Discipline

- do not turn project README files into config-key catalogs
- keep the complete runtime config schema, defaults, comments, and clamped ranges in `config/runtime.example.toml`
- in project README files, mention only config groups or operator workflows that are commonly changed or needed for setup/troubleshooting
- do not document one-off debug flags, maintenance toggles, hidden compatibility fallbacks, or rarely changed config keys in project README files unless they are part of a normal operator workflow
- if a maintenance script lives in a shared package, document the script in that shared package README and link to it only when the app README has a specific operator workflow that requires it
- avoid repeating the same command, config key, or behavior explanation across shared and app README files; choose one canonical owner and keep other docs as short pointers only when needed

### Wrapper and Orchestration Inheritance

- if a wrapper or orchestration layer needs to expose upstream metadata, pass through or parse the canonical upstream artifact instead of reconstructing it with local placeholders or guessed values
- if an orchestration or producer workflow already has a shared downstream writer for user-facing notes or documents, keep the producer responsible only for orchestration and structured payloads; do not let it own a second local copy of the final note contract
- for user-facing output contracts such as final summaries, created-vs-updated reports, or section ordering, keep one canonical definition in the deepest owning workflow and make wrappers inherit it instead of restating the same format in multiple places
- designate one owner of semantic composition for each published result; if several structured sources contribute, name their combining component explicitly; renderers, transports and wrappers must not independently add the same facts or conditions to an already composed result
- multiple physical representations are allowed as derived views of that owner; this does not require storing the result as a single string
- when changing the content contract, check producers, transformations, consumers and actually assembled prompts; remove obsolete parallel schema fields unless an active consumer or supported compatibility obligation still requires them
- if a wrapper delegates note creation, document rendering, or another structured-output workflow to a deeper canonical owner, delegate the final write path as well instead of reusing only a local formatting helper from that owner while bypassing its route resolution, save logic, or final contract checks
- apply the same inheritance rule to final validation layers: if a wrapper delegates note creation, document rendering, or another structured-output workflow to a deeper canonical owner, the wrapper must inherit that owner's final compliance passes and quality gates instead of silently shortening the validation path

### Contract and Documentation Discipline

#### Skill Rule Context Loading

- at the start of each new skill workflow run, load the full applicable rule context before acting; a new skill workflow run starts when a user request invokes a skill for a new substantive task, source, artifact, workflow, or external target
- for that run, read `RULEBOOK.md`, the invoked skill's `SKILL.md`, every directly referenced rule, config, convention, template, or route file required by the selected workflow path, and any delegated skill rules when the selected skill explicitly delegates part of the workflow to another skill
- links explicitly marked as bibliographic or provenance references are not required rule-context inputs; do not open or fetch them merely because they occur in a local instruction file; follow the local owner's source-refresh policy, while preserving separately required source reads for the user's actual task
- read each required rule file completely to EOF before proceeding; use [File and Context Reading](./AGENTS.md#file-and-context-reading) for output budgeting, chunking, and recovery from truncated output
- after the rule context is fully loaded, reuse it for follow-up turns inside the same workflow run instead of reloading everything for review, rename, rewrite, quality-check, approved-write, or final-verification requests
- if chat context was compacted or summarized during an active skill workflow run, treat the summary as usable for rule-context continuity only when it explicitly states that the full required rule context was loaded successfully for this run and lists the relevant skill/rule files; otherwise reload the missing or uncertain rule context before continuing
- when summarizing an active skill workflow run, include whether the full required rule context was loaded, which skill/rule files were included, and whether any required read was truncated or uncertain
- only report rule-context loading status when there is a problem; do not announce successful rule loading or normal reuse of already loaded rules
- if an earlier rule-context read was incomplete, truncated, uncertain, or a newly required rule file appears, state that the rule context is incomplete and load the missing rule context before continuing

#### Contract Ownership and Validation

- when renaming or moving a rule section, search for references to its previous title or anchor; update affected consumers in the same change, preserving the rule's meaning and canonical ownership
- if behavior changes, reconcile affected code, tests and documented contracts in the same change; use [Documentation Rules](#14-documentation-rules) to decide whether new documentation is needed
- when a top-level project, tool, or workflow becomes a meaningful navigation anchor, update both the root `README.md` project index and the root `AGENTS.md` repo layout in the same change
- when a workflow grows beyond a few pages of rules, split it into one thin entrypoint plus canonical reference docs; keep the entrypoint focused on sequencing and keep detailed policy in the deepest owning reference file
- when a stateful workflow grows beyond a small prototype, define a rollout split such as `core`, `optional`, and later stages instead of treating every planned capability as equally urgent
- for the earliest releaseable stage, define one reference end-to-end user journey and treat it as the gate for scope decisions; capabilities that do not improve that journey should not block the first release
- for each major module, skill, or subsystem in that earliest stage, define a concrete minimum definition of done so implementation does not drift into feature-complete ambitions before the short journey works
- if an entrypoint file still repeats a rule family in short form, keep it as a brief guardrail summary only; the detailed wording, examples, and edge cases must still live in the canonical owner
- when an entrypoint delegates formatting or content rules to a canonical reference document, it must still put every major rule family from that canonical owner onto the mandatory execution path of the workflow; a vague pointer like "apply conventions" is not enough when operators or agents could otherwise skip whole families
- when a workflow relies on structured metadata such as frontmatter, route payloads, manifests, or config blocks, validate that metadata after the final manual rewrite or merge instead of trusting an earlier draft
- when a workflow produces structured documents with formatting and schema rules, run one final holistic compliance pass after any late manual edit or merge instead of validating only the thing that was just changed
- when a workflow also maintains a local contract checker or regression harness for those structured outputs, keep that harness focused on mechanically checkable constraints such as schema, formatting, links, and explicit preservation rules
- when a new mechanically checkable output rule is added to such a workflow, update the checker or regression fixtures in the same change so the documented contract and the executable contract do not drift apart
- when a workflow already has a local contract harness, any change to that workflow's output contract, checker, or contract-facing documentation should trigger the harness before the change is considered complete, even if the edit looks like "docs only"
- when documenting a workflow rule, prefer concrete behavioral requirements over vague verbs such as `append`, `clean up`, `normalize`, `improve`, `update`, or `fix` when more than one exact operation is plausible
- if a rule depends on position, ordering, insertion point, stop condition, or fallback behavior, spell that out explicitly instead of relying on implication or common sense
- when a quality rule is primarily semantic or editorial and cannot be exhaustively reduced to deterministic pattern matching, keep the canonical rule in documentation and treat any checker coverage as partial regression protection only
- for such semantic or editorial rules, document the human pass as mandatory, label the checker coverage as partial in the owning test matrix or checker docs, and do not present representative pattern checks as if they fully prove compliance
- if a checker is added for that kind of rule family, prefer a small number of durable failure classes over a long brittle blacklist of recent wording examples
- when changing a shared rule, encode the underlying invariant rather than the last observed example
- prefer a general rule that covers the failure class over a narrow patch tied to specific words, labels, route/type pairs, or one recent incident
- use example-specific wording only when the contract truly depends on canonical fixed identifiers such as schema-owned labels, manifest keys, config fields, or other explicit vocabulary
- when changing the identity, layout, install root, vendor root, runtime path scheme, config location, wrapper relationship, or other structural boundary of a repository-managed tool, audit every path-based dependency and legacy coupling before considering the migration complete
- this migration audit rule applies not only to renames, but also to moves, splits, merges, wrapper extraction, runtime relocation, vendor-directory reshaping, config-root changes, and similar structural refactors
- after such a structural migration, add or update a regression check that the new tool no longer depends on obsolete paths, old install names, legacy sibling layouts, or previously copied runtime roots unless backward compatibility is explicitly documented and tested
- for migrations, conversions, rewrites, or normalization passes over existing material, preserve by default and transform by explicit exception; removal or strong compression must have a stated reason rather than being justified only by neatness or shorter length
- when a workflow deletes content, relocates it, or substantially adapts its meaning or operational role, disclose that change explicitly in the owning report, summary, or migration notes instead of leaving operators to infer it from the final artifact alone
- do not replace concrete useful material such as examples, templates, checklists, structured specimens, or other directly usable blocks with a more abstract summary unless a clearly identifiable functional equivalent survives in the same workflow
- when de-branding, anonymizing, or generalizing source-specific material, preserve any underlying quality baseline, contrast pattern, or validation value that the original example provided; remove incidental identity, not the practical standard it was teaching
- when one workflow produces multiple artifacts with different operational roles, prefer cleanly separated artifacts over hybrids, and make each artifact responsible for one role rather than blending several incompatible responsibilities into one file
- before compressing or deleting a useful block because it feels too heavy in its current location, apply [Documentation Rules](#14-documentation-rules); when its continued role justifies retention, test relocation to the correct canonical owner before choosing lossier transformations
- for complex multi-file or multi-output systems, maintain a regression harness for mechanically checkable contract rules and update that harness in the same change when the output contract evolves

### Agent Coding Discipline

- treat coding work as a constrained execution task, not as permission to improvise product decisions, architecture changes, or cleanup outside the user request

#### 1. Think Before Coding

**Don't assume. Don't hide confusion. Surface tradeoffs.**

- before implementing, state assumptions explicitly when they affect behavior, scope, or risk
- if more than one plausible interpretation exists, surface the alternatives instead of silently choosing one
- if a simpler approach exists, say so and push back when the requested direction is overbuilt
- if a key requirement is unclear, stop and name the exact confusion instead of filling the gap with guessed intent
- when presenting findings or recommendations, distinguish observed project facts, requirements or guidance from named sources, and your own proposals or assumptions; do not attribute project-specific decisions or unmeasured defaults to a source that does not prescribe them

#### 2. Simplicity First

**Minimum code that solves the problem. Nothing speculative.**

- do not add features beyond what was requested
- do not introduce abstractions for single-use code
- do not add flexibility, configurability, or extension points that were not requested
- do not add defensive handling for scenarios that are impossible or unsupported in the current system
- if the implementation is materially longer or more layered than necessary, rewrite it smaller before calling it done
- use the senior-engineer test: if a strong reviewer would call the solution overcomplicated, simplify it

#### Prefer Established Solutions

- before designing a new mechanism, inspect the nearest working project equivalent, including its implementation, consumers and relevant checks; reuse or extend it when it meets the requirement; introduce a separate mechanism only for a concrete gap; keep this inspection proportional to the task, and check native platform tools and maintained solutions when no suitable project equivalent exists
- when an optional capability fails, consider supported disabling or an already permitted simplification before repairing or replacing it; preserve mandatory behavior, obtaining scope approval when the simpler option would change the agreed contract
- prefer the suitable option with the lowest operational and maintenance burden; assess required behavior, security, compatibility, cost, reliability, updates and recovery rather than code size alone
- for service installation and lifecycle management, prefer supported package managers, service managers and declarative configuration over custom installers, manually managed binaries or duplicate lifecycle logic
- write a custom implementation only when no suitable solution exists or a checked alternative materially fails a concrete requirement; name the alternative, the specific gap and the minimum custom behavior needed in the existing plan or review, without requiring a separate report
- when only integration is missing, add a thin adapter around the established mechanism and leave supported installation, updates and lifecycle operations with that mechanism
- keep discovery proportional to the task: an obvious native option needs an applicability check, not an exhaustive market survey; when external capability or support claims affect the choice, verify them against current authoritative documentation
- explicit user choices and existing approval, verification and recovery boundaries still apply; choosing an established solution does not authorize installation, migration, paid services or changes outside the task

#### 3. Surgical Changes

**Touch only what you must. Clean up only your own mess.**

- when editing existing code, change only lines that trace directly to the user request
- do not opportunistically improve adjacent code, comments, naming, or formatting
- do not refactor unrelated code just because you noticed a better shape
- match the existing local style unless the user asked for a broader cleanup
- when changing one aspect of an artifact or system, preserve other aspects outside the requested scope; change them only when necessary to achieve the requested outcome, explain the dependency and keep coupled changes minimal
- if you notice unrelated dead code or debt, mention it separately; do not remove it unasked
- remove imports, variables, functions, or files only when your own change made them unused
- do not treat pre-existing dead code as part of your cleanup budget unless the user explicitly asked for it
- when applying manual file edits, follow Patch Hygiene: keep patches small, refresh context for dirty files, and verify the diff before stacking more edits

#### 3a. Patch Hygiene

**Small patches, fresh context, immediate verification.**

- prefer one `apply_patch` call per file unless a single atomic change genuinely requires multiple files
- do not patch multiple dirty or staged files in one `apply_patch` block
- before editing a dirty, staged, or recently generated file, reread the exact target fragment that will be changed
- keep patch context minimal but unique: use the nearest stable surrounding lines, not an entire section or large block
- when a change needs several hunks in the same file, split them if each hunk can be verified independently
- after a patch to a sensitive, dirty, staged, generated, or contract-bearing file, inspect that file's local diff before stacking more edits on top
- if a patch fails to apply, do not retry the same broad patch; narrow it to one file and one hunk, refresh the surrounding context, then retry
- use mechanical rewrite tools only for intentionally broad, repetitive edits; before doing so, count matches, run the rewrite once, and inspect the resulting diff
- this section governs manual patch edits; whole-file artifact promotion from staging or scratch may use the workflow's canonical one-write promotion path followed by read-back and contract verification

#### 4. Goal-Driven Execution

**Define success criteria. Loop until verified.**

- translate vague tasks into verifiable outcomes before implementation
- before substantial planning, review or final verification, reconcile mandatory requirements, scope exclusions and open decisions with the latest applicable user instructions. Later corrections supersede only conflicting requirements. Preserve compatible obligations and exclusions. Distinguish user decisions, observed facts and assumptions. Do not treat exploratory discussion or silence as approval
- prefer checks that can prove the change, such as a reproducing test, a contract check, or an explicit observable behavior change
- treat reported defects, including review findings, as hypotheses until verified. Before implementing a fix, establish the cause of the contract violation using a reproducing test, a discriminating probe or other relevant evidence, then verify that the change addresses it. Exception suppression, fallback values and retries count as a correction only when they implement the intended failure-handling contract
- for multi-step tasks, state a short plan where each step names its verification check
- for substantial multi-step implementation, organize the plan into small, independently verifiable steps
- each step must state its outcome, prerequisites, relevant contracts/settings, mandatory conditions, test scenarios, and completion checks; verify that it can be followed using the shared contract, the step, and its precise references, with dependencies and checks available at that point
- after inspecting the necessary contracts, implement the nearest small, testable behavior through RED -> GREEN -> REFACTOR before moving to the next behavior; do not postpone feedback to design every remaining substep in detail; coordinated schema, transaction, or public-interface changes still require defining their shared contract first, and shorter cycles must preserve all requirements and acceptance criteria
- keep shared contracts, defaults, and repeated execution rules under one canonical owner; include critical step-specific conditions directly, reference shared details, and map every mandatory requirement to an implementation step and a verification check
- when several components must compose, plan an early observable end-to-end slice using bounded fixtures where appropriate, then extend it; distinguish fixture integration from working external integrations
- after each completed step or interruption, update execution state and history under [Implementation Plans and Execution Records](#implementation-plans-and-execution-records); update the plan itself when requirements or accepted decisions change
- do not stop at `implemented`; verify mandatory success criteria or record an honest stop under the bounded improvement policy below, with unmet criteria and blockers explicit
- prefer strong, local success criteria over broad phrases like `make it work`, because weak criteria force repeated clarification and invite silent drift
- before asserting a pipeline-wide property, inspect the relevant path from producer through transformations to consumers; a property of one component does not establish the same property for the whole workflow
- limit each claim to the scope actually verified; distinguish self-review, automated checks, independent review, code inspection, and demonstrated runtime behavior, naming the applicable method and remaining limits in substantial verification reports
- mechanical artifact validation must consume the current saved artifact; if it uses a separately maintained model, inventory or graph, first verify that representation against the artifact and identify the revision checked; report only the properties actually established by that check
- follow [File and Context Reading](./AGENTS.md#file-and-context-reading) when scoping reads and handling output limits; partial output remains incomplete evidence, and Skill Rule Context Loading defines when full rule-file coverage is required

##### Bounded Improvement and Stopping Policy

- default to the smallest complete implementation stage that delivers the agreed outcome with mandatory verification; this applies to ordinary development without a separate MVP designation, and does not require a separate plan or execution records for a small self-contained task
- before substantial iterative work, define a measurable Definition of Done; distinguish mandatory requirements, critical blockers, explicitly acceptable limitations and optional improvements
- use achieved results, material architecture growth and acceptance expansion as the primary scope controls: close the stage when its mandatory criteria are verified; review scope before adding an unplanned subsystem, service, durable state or protocol, or making an additional scenario a blocking acceptance condition
- repeated corrective cycles without measurable progress and an expanding prerequisite chain before the first useful integration are early scope-review signals; compare the current approach with the smallest viable alternative before adding more infrastructure or test harnesses
- at scope review, stop expanding the disputed part, report the verified result, unmet requirements, concrete complexity or effort change and simpler alternatives, and recommend what can move to backlog; obtain the owner's decision before changing agreed obligations or materially changing architecture, while continuing independent authorized work
- record discovered optional improvements and work deferred or left unfinished when the stage stops in the project's existing backlog, without creating a parallel idea tracker; keep entries compact: problem, current limitation, deferral risk and existing safeguards, return trigger and an effort estimate only when justified; recording an item does not authorize implementation
- use a stable item ID and descriptive title, followed by `Pareto`, `Why`, `Proposal`, `Constraints` when needed, `Trigger` and `Acceptance`, in that order; omit routine status, category and idea-creation dates, while preserving consequential deferral decisions, unmet checks and relevant source provenance
- start `Pareto` with `Benefit: <level> — Cost: <level>`; evaluate the smallest useful scope in current project conditions, without a separate verdict or confidence score
- `Benefit`: `High` materially advances a project goal or reduces a significant risk; `Medium` solves a noticeable local problem or recurring inefficiency; `Low` provides a minor convenience or limited current value; use `Unknown` when the expected benefit cannot be assessed from available evidence
- `Cost` includes implementation, verification, migration risk and ongoing maintenance: `Low` is a local, readily reversible change with simple checks; `Medium` coordinates components with integration checks or a manageable migration; `High` involves a sensitive migration, difficult recovery or a new maintained subsystem; use `Unknown` when these costs cannot be assessed
- `Why` states the problem, expected outcome, affected current or prospective consumers and supporting evidence or uncertainty; `Proposal` describes the smallest useful change; `Constraints` preserves dependencies, risks, safeguards and scope boundaries; `Trigger` states when to reconsider the item; `Acceptance` defines an observable result, not a detailed implementation plan
- distinguish expected benefit from an observed result and state uncertainty rather than inventing demand, reuse or savings; preserve useful references, variants and recovery conditions when merging old fields, and keep project-specific restrictions with the affected items rather than imposing them on the entire backlog
- prioritize using the Pareto principle: select the smallest set of changes expected to deliver the largest useful effect relative to implementation effort, migration risk, financial viability and ongoing operating/maintenance cost; this is a decision heuristic, not a literal 20%/80% guarantee or permission to weaken mandatory safety and acceptance criteria
- give current evidenced needs more weight than hypothetical reuse and reassess ratings when their assumptions change; do not imply measured ROI, delivery estimates or an approved implementation order from qualitative ratings; extraction does not recover sunk engineering effort, and no separate scoring framework or parallel priority register is required by default
- a backlog entry alone does not remove a mandatory requirement from the stage; keep it unmet in the plan/execution state until the owner approves a scope change, and block dependent operations when an unresolved issue risks data, access or security rather than treating deferral as safe completion
- for experimental development, complex debugging and optimization, set a finite iteration budget and applicable time, cost and resource limits before starting; routine TDD cycles within approved scope need no new approval
- account for experiments, corrective work and remaining effort at the whole-stage level as well as within each attempt; preserve consumed budgets across renamed experiments, approach changes and resumed sessions under the existing execution-record contract; treat elapsed time or cost as additional scope signals without a universal minute threshold, and distinguish observed work from external waiting or unknown effort
- each iteration needs a concrete problem, testable hypothesis, expected result, verification method and stop criterion; start another only with new evidence or an explainable hypothesis
- before a costly experiment, check its available cheap prerequisites: required arguments, path access and ownership, working directory, effective configuration roots and rendering where relevant; use existing records and budgets, without treating preflight as new authorization or resetting consumed attempts
- stop further optimization when sufficient quality is verified, the budget or iteration limit is exhausted, improvement is no longer measurable, fixes systematically introduce comparable defects, complexity outweighs benefit, or progress requires a material revision of approved architecture or scope
- do not continue merely because a better solution might exist; do not automatically reset the iteration counter, expand scope or extend the budget at its limit; obtain authorization before changing agreed limits or material scope
- necessary fixes and tests that establish agreed criteria remain in scope; optional failure matrices, optimization and stronger guarantees do not become mandatory merely because they are possible; reuse applicable verification evidence under [Test Rules](#13-test-rules), so recording results alone does not trigger another runtime acceptance cycle
- at a stop, record the achieved result, remaining defects and unmet criteria, evidence and available options: accept only explicitly permitted limitations, move optional improvements to backlog, roll back to a verified version, stop rollout because of blockers, or propose a separate bounded plan
- `Loop until verified` requires verified mandatory criteria or that honest recorded stop; exhausted budgets and unsafe results never count as successful completion

#### 5. External OS Services and Signing Agents

**Treat service installation and external signing as system mutations.**

- run installers or reinstallers that mutate macOS `launchd` state outside the sandbox with explicit approval
- run Git commit or amend operations that require external signing agents outside the sandbox with explicit approval
- do not fall back to unsigned commits unless the user explicitly approves that security downgrade
- when SSH commit signing is used through 1Password, run signing with access to the 1Password SSH agent socket and verify the result before reporting success
- do not treat sandbox failures from `launchctl` as application failures; rerun the canonical installer outside the sandbox before debugging service code
- after code, shared runtime, copied service-root files, or runtime config changes, prefer the canonical installer over a restart-only script
- restart-only scripts are appropriate only when the installed service root already contains the intended code and config
- for macOS LaunchAgents, prefer a stable executable launcher wrapper as `ProgramArguments[0]`; let that wrapper invoke shell runners through `/bin/bash`

#### 6. Runtime Limits and Operator-Visible Guardrails

**Make behavioral limits visible to operators.**

- any timeout, row limit, token/output cap, batch size, retry count, cache TTL, or worker lifetime that affects operator-visible behavior must be present in runtime config or documented as a protocol/API invariant
- config examples must include a nearby comment explaining what the limit bounds and whether it applies per item, per request, per command, or to the whole process
- if code clamps a config value to a range, the nearby config comment must state that range with `Values are clamped to ...`
- avoid hidden fallback constants for business behavior; use code defaults only as compatibility fallbacks for missing older configs
- reconcile limits across stages and retries: aggregate work, intermediate growth, input/output tokens with completion reserves, calls, cost, storage and elapsed time must fit the shared budget and whole-run deadline; a per-step limit alone does not establish feasibility

Examples:

- `add validation` -> `write tests for invalid inputs, then make them pass`
- `fix the bug` -> `write a test that reproduces it, then make it pass`
- `refactor X` -> `ensure relevant tests pass before and after`

## 1. Architecture Rules

Use a split architecture instead of a single monolith:

- `interaction bridge`: receives operator input from chat, CLI, webhook, UI, or another thin interface layer and returns results
- `worker/data client`: performs actual business operations
- `runtime config`: local-only machine config
- `project data`: SQLite, offsets, exports, media, logs
- `service wrapper`: background daemon runner

Recommended pattern:

- keep transport- or surface-specific API logic in one script or module
- keep heavy business, data, or history logic in a separate script or module
- let the thin interface layer invoke the worker/data client through a stable contract
- keep command syntax stable across the user-facing surfaces that intentionally expose the same action
- separate data ingestion from downstream enrichment, AI analysis, export, or delivery whenever possible
- treat persisted raw data as the system of record and run expensive analysis as a second stage over stored data
- if multiple sources are processed in one run, keep source-level work units isolated so failures and summaries can be reported per source
- when outputs are independently useful, prefer progressive delivery per source over waiting for one final all-or-nothing payload

Use the architecture rules in this order:

1. define the runtime structure
2. define the command boundary and mutation ownership
3. define the workflow entity/state model
4. define how thin surfaces behave, including degraded mode
5. define approval, audit, idempotency, and automation constraints
6. only then harden database runtime behavior

### Modularity and Refactoring Decisions

- for new or changed code, apply the applicable language-specific code conventions and project contracts; keep language-specific coding details and numeric review signals in their canonical convention documents rather than duplicating them here
- before extending a file that reaches a convention's review signal, or adding an independent responsibility at any size, assess whether the new logic belongs with its current owner
- when that review is triggered, briefly propose the useful options: keep the code together with a reason, simplify it within the file, or extract a cohesive module; state the expected maintenance benefit and any added coupling or compatibility cost
- refactor only when it improves understanding, modification or verification; file length alone does not justify extraction, new layers, interfaces or wrappers; preserve cohesive transaction and state ownership and avoid introducing cyclic dependencies or duplicated policy
- apply these recommendations with judgment, not mechanically; whenever there is doubt about applicability, benefit, compatibility, the intended boundary or authorization, ask the user before making the disputed decision or change; continue only work that does not depend on that answer
- an explicitly agreed decision to retain a cohesive large module is valid; record its reason in the existing plan or review record and revisit it when responsibilities or relevant risks change, rather than demanding the same justification for each minor edit
- keep structural refactoring separate from behavior changes and broad formatting; reorganize tests only when it has its own substantial maintenance or verification benefit, while allowing necessary import and dependency-patching updates
- verify relevant behavior before and after a refactor and account for supported imports, CLI entrypoints, installers and copied runtimes; use the existing verification and deployment rules rather than treating a file move as proof of compatibility

These judgment and exception provisions concern maintainability recommendations;
they do not waive mandatory security, authorization or verification requirements.

### Core Runtime Structure

- when a local workflow grows into a stateful system with persistent data, AI-assisted steps, multiple interfaces, or a future UI/API, prefer a service-first modular monolith before splitting into separate services
- use one canonical runtime project that separates at least:
  - `domain`: entities, invariants, policies, lifecycle vocabulary
  - `application`: commands, queries, handlers, use cases
  - `infrastructure`: repositories, migrations, storage adapters, projections, parsers
  - `interfaces`: CLI, chat glue, skill glue, webhook, future API, future UI backend
  - `ai`: optional model-facing adapters or engines with structured input/output contracts
- if the earliest stage does not justify a dedicated `ai/` layer yet, keep AI calls isolated behind application-level adapters that can later move into `ai/` without changing the command/query model
- keep storage-oriented subsystems inside `infrastructure`; do not let a database helper, repository package, or storage bundle become the public API of the whole system
- if a system exposes a named storage-oriented subsystem, treat it as persistence infrastructure only; canonical business mutations must still enter through application command handlers

### Shared Runtime Extraction Rules

- if the same low-level runtime mechanism starts to repeat across multiple top-level projects, make `common/` its canonical owner instead of keeping project-local copies
- move only domain-agnostic runtime primitives into `common/`; do not use `common/` as a dumping ground for shared business logic
- when a helper moves into `common/`, treat changes to it as compatibility-sensitive for every dependent project
- if project-local code needs different business behavior, keep that behavior in the project and layer it on top of `common/` rather than turning `common/` into a product-specific module

### Command Boundary and Mutation Ownership

- if a system combines persistent workflow state, AI surfaces, CLI, and UI, keep the canonical business logic and state transitions in one deterministic application/service layer
- do not let AI mutate canonical workflow state directly; AI may propose, generate, summarize, classify, or advise, but state changes must still flow through deterministic handlers
- do not let UI or other interface layers write directly to the database; every mutation must go through command handlers in the canonical service layer
- do not let skills, wrappers, or interface adapters own canonical operational logic when a shared service layer exists; they should orchestrate or adapt that logic, not redefine it
- route all state-changing operations through command handlers and all queue/view construction through query or projection handlers instead of ad hoc SQL from multiple surfaces
- validate and parse external data at the applicable trust boundary; internal consumers use the established contract; revalidate at a new trust boundary or when a guarantee may no longer hold, including authorization, freshness and concurrent-state checks where required
- where it simplifies verification, separate business computations from network, filesystem and other side effects without introducing unnecessary layers or splitting canonical transaction and mutation ownership
- before adding synchronization, check whether shared mutable state is necessary; give independent operations independent state, while retaining one canonical owner for shared business facts; for genuinely shared state, define mutation ownership and how concurrent writes are coordinated

### Workflow State and Entity Model

- when a workflow tracks business progress over time, define one canonical entity vocabulary before adding UI views, agent wrappers, reports, or automations on top of it
- for new or changed models, express material invariants through suitable types, constructors or storage constraints where practical without unnecessary model complexity; enforce remaining invariants in the canonical state-changing handlers
- when a representation change can affect a hash or operation identity, validate or canonicalize before deriving that identity; hash and persist the same canonical value and verify the actual storage/serialization round trip
- accept asynchronous results and deferred callbacks only for the current operation and an allowed state; release its owned resources, including timers, on completion and prevent stale callbacks from replacing its result; a cancellation request does not prove cancellation of an external effect
- define the independently meaningful processing unit and distinguish technical termination, coverage completeness, structural validity, semantic correctness and publication; none of these outcomes substitutes for the others, and complete input/processing counts do not establish semantic completeness
- define atomicity and localize failures to the smallest contractually independent unit; retain confirmed partial progress when the operation allows it, distinguishing incomplete responses from valid empty results; before continuing after a handled failure, record the completed unit's actual outcome rather than inferring success from advancing to the next unit; distinguish attempt, phase, source and whole-run outcomes
- define retry, repair, resume and invalidation at those boundaries; cover failure between an external call, its receipt and a checkpoint, reconciling uncertain effects before replay
- for filtering, merging, deduplication, compaction, summarization and repair, define permitted information loss in the project contract; trace required facts, independent events, conditions and provenance through producer, transformations and final consumer; results must not claim completeness beyond the evidence
- distinguish primary business entities from their occurrences, events, or derived views; do not collapse canonical records, source-specific sightings, reminders, audit entries, and projections into one overloaded table or object
- keep workflow stages separate from orthogonal flags such as hidden, processed, archived, blocked, or materially_changed; do not overload one status field to mean both progression and side-condition overlays
- if several related state machines exist, such as item workflow, external action progress, human touchpoints, or review flows, keep them explicitly separate unless they truly share the same lifecycle semantics
- do not require empty placeholder operational records just to satisfy a theoretical schema; create touchpoints, reminders, interviews, reconciliation items, or similar records only when the corresponding real-world event or intent exists
- when a system suppresses rediscovery, deduplicates history, or routes changed records into review buckets, encode that as canonical business logic in one owning layer instead of reimplementing it independently in UI filters, agent prompts, or report scripts
- when a new surface needs a queue, dashboard, or operator list, build it as a projection over canonical entities and states rather than as a second mutable state store
- when sources or results change, assess dependent artifacts against the project's version, freshness and snapshot contract; invalidate only dependent artifacts made unsuitable for the intended operation, and verify the applicable source/result version at publication or restoration; a valid historical snapshot need not become stale when its source changes
- preserve required dependencies or a supported reconstruction path for promised reading, verification, redelivery or restoration, even after a task completes or fails; distinguish these obligations from ordinary reuse-cache retention; after dependency expiry, apply the declared restoration/recomputation policy or explicitly refuse an operation that can no longer be supported
- preserve confirmed and uncertain external-effect history independently of result validity and temporary execution state; recomputing or invalidating a result, deleting or restoring internal state does not authorize repeating a confirmed action; reconcile uncertain effects before retry
- keep durable results, audit, usage, costs and delivery receipts distinct from temporary execution checkpoints and caches, each under its own existing retention contract; inspect cascade/delete dependencies so temporary cleanup cannot erase retained history
- reading a retained historical result must not require executing an obsolete algorithm when the necessary data is already available; retain a supported legacy execution path while existing jobs still need it to resume; refuse explicitly retired versions on execution/resume instead of silently queuing replacement work

These lifecycle rules require neither indefinite retention nor a new archive subsystem.

### Surface Independence and Degraded Mode

- atomicity for a skill, wrapper, CLI, or interface surface means a self-contained operator scenario, not an independent copy of shared domain logic
- if a shared service layer exists, do not reimplement separate local versions of profile schemas, lifecycle states, approval semantics, artifact identity, storage assumptions, or quality gate contracts in each surface
- when a surface must still be usable without the shared backend, define an explicit degraded mode instead of pretending the full system contract still holds
- degraded mode may generate drafts, analyses, checklists, or recommendations, but it must not falsely claim persistence, lifecycle mutation, durable artifact identity, history-aware dedupe, or reconciliation guarantees that require the missing backend
- when running in degraded mode, make that limitation visible in the output contract instead of silently returning a draft that looks like a committed system fact

### Approval Separation

- treat content acceptance, quality validation, and permission to perform an external action as three separate contracts even if they often appear in the same workflow
- `artifact acceptance` means the operator accepts the content or draft as acceptable
- `quality gate result` means the system considers the artifact structurally and semantically safe enough for its intended class of use
- `external action approval` means the operator authorizes a concrete external mutation such as send, publish, submit, refresh, hide, or update
- do not let one of these confirmations silently stand in for the others
- when a workflow can affect outside systems or public-facing outputs, require the exact combination of approvals that matches that action rather than relying on one overloaded `approved` flag

### Audit, Idempotency, and Automation Safety

- design state-changing commands to be idempotent where practical; when true idempotence is not possible, require an explicit idempotency key or a detectable duplicate policy
- a retried command must not create a second business fact just because an agent, scheduler, wrapper, or operator repeated the same request
- if a repeated command cannot be auto-resolved safely, return a review outcome instead of silently creating duplicates
- perform validation, invariant checks, state mutation, audit-event creation, and any required usage-event creation as one logical mutation unit
- do not commit a state change without its corresponding audit record
- do not emit an audit record that claims a state change which was not committed
- if a workflow creates reminders, schedules, queues, or follow-up items, do not imply background execution that the system does not actually perform
- reminders, scheduled items, and daily action lists may surface required work, but they must not be presented as completed sends, submits, publishes, or other external actions unless that action was explicitly executed and recorded

### Database Runtime and Transaction Rules

- when multiple local tools use the same database engine, prefer one shared repository-wide helper module for engine setup, connection defaults, and transaction helpers instead of duplicating low-level connection code in each project
- keep operator-tunable database runtime settings such as lock wait limits, busy timeouts, retry ceilings, transaction modes, or durability knobs in config or a version-controlled shared config bundle rather than hardcoding them in many call sites
- favor safe-by-default connection behavior for long-running or scheduled jobs; if an engine supports autocommit plus explicit transactions, prefer that over long implicit write transactions
- keep write transactions short and explicit
- do not hold a write transaction open across network calls, `await` boundaries, subprocess execution, OCR, user interaction, or long filesystem scans
- if a logical write unit spans multiple statements, wrap only that database-only unit in an explicit transaction helper and ensure rollback happens on failure
- if a workflow performs slow external work before writing, stage that work in memory or temporary files first and enter the write transaction only for the final database mutation step
- bound lock waits with engine-appropriate settings such as busy timeouts or lock wait limits so competing runs fail clearly instead of hanging indefinitely on the database layer
- close database connections in `finally` blocks or equivalent structured cleanup paths
- if a scheduled or one-shot process can block future runs by holding a database lock, design its TTL and its transaction scope together; process-level timeouts do not replace transaction discipline
- if a runtime is deployed into a copied service root, deploy the shared database helper and its shared config bundle with that runtime so installed code and repository code do not diverge in lock behavior

## 2. Config Rules

Tracked config:

- commit `config/runtime.example.toml`
- keep only examples and non-sensitive defaults there

Local config:

- use `config/runtime.local.toml`
- do not commit it
- keep all machine-specific settings there

Rules:

- command-line explicit values override config
- if an operator omits an input target, source, profile, or scope selector, use configured defaults
- if an operator explicitly provides a target, source, profile, or scope selector, ignore conflicting config defaults for that run
- if runtime behavior is tuned by prompts, thresholds, limits, budgets, sizing formulas, section aliases, or other operator-facing knobs, keep those values in one canonical config or version-controlled bundle instead of hardcoding editable copies in code
- all operator-tunable runtime ceilings such as total run timeouts, retry budgets, batch sizes, and output limits must live in config with explicit units
- when code still needs a constant because of an external protocol or library boundary, document that upstream constraint next to the constant and keep the effective operator-tunable value separate in config
- do not hide derived runtime behavior behind undocumented formulas or silent clamps; if one config value is expected to be sized from another, put the exact practical formula and the current sample inputs next to the owning config fields
- when several profiles share the same operator-facing knob, keep that knob in one shared config block and let per-profile sections override only the values that truly differ by profile
- for local Codex skills, keep exactly one editable `config/runtime.local.toml` in the repository skill folder
- for repository-managed local Codex skills, keep the repository copy under `skills/<skill-name>/` as the single editable source of truth for code, prompts, references, docs, and install helpers
- install repository-managed local Codex skills into `~/.codex/skills/<skill-name>` through a skill-local `install-local.sh` script rather than by ad hoc manual copying
- treat the installed `~/.codex/skills/<skill-name>` copy as a deploy artifact, not as a second editable workspace
- after changing a repository-managed skill, refresh the installed copy by rerunning its `install-local.sh` script instead of patching files under `~/.codex/skills` directly
- keep the install pattern consistent across local skills: resolve the source directory from the script location, target `${CODEX_HOME:-$HOME/.codex}/skills/<skill-name>`, and make the script safe to rerun for normal refresh flows
- if the skill is also installed under `~/.codex/skills`, the installed copy should point to that same repo file instead of keeping a second divergent local config
- if a skill is only an orchestration layer over other local skills, prefer pointing at the sibling skills' local configs instead of copying the same machine-specific values into another file
- if a repository-managed tool or skill depends on third-party code that has been security-audited or otherwise explicitly approved, treat the audited vendored copy and its exact approved version set as the only normal install source
- do not silently fetch, upgrade, or replace such audited dependencies from the internet during ordinary install, bootstrap, repair, or refresh flows
- any change to a vendored dependency version, wheel set, source bundle, plugin, helper binary, provider implementation, or other audited third-party runtime input must be treated as an explicit re-audit event rather than as routine maintenance
- when a dependency is intentionally pinned because only a reviewed version is trusted, commit the audited inputs needed for reproduction and make the install path consume only those tracked audited artifacts by default
- a repository-managed tool, skill, or local service must not depend on hidden runtime state that exists only in a previously installed copy, old deployment directory, manual operator setup, or other non-repository location
- every required runtime asset must be either tracked in the repository as an audited input or bootstrapped deterministically from tracked audited inputs during install
- track audited third-party inputs such as reviewed source bundles, reviewed wheel sets, reviewed plugins, reviewed provider code, and pinned lockfiles as repository assets when they are required for trusted offline or deterministic install
- do not treat generated runtime outputs such as `venv/` directories, transient caches, installed package trees, compiled bundles, or one-off operator-built environments as the canonical source of truth
- if a generated runtime output is required for execution, it must be reproducible from the tracked audited inputs through a documented bootstrap step
- if a local skill or service requires vendored runtimes, wheels, plugins, helper binaries, models, or provider assets, its install script must validate their presence and bootstrap the runnable local runtime explicitly
- a successful install must leave the tool runnable without requiring legacy sibling installs, manual copying from older paths, or undocumented post-install repair steps
- install scripts must fail clearly when required audited inputs are missing instead of silently producing a partially installed runtime
- if a tool depends on vendored third-party runtime assets, include regression coverage for the runtime contract, not only for business logic
- such runtime-contract coverage should verify the required vendor layout, successful local bootstrap from tracked audited artifacts, basic import or execution viability of the bootstrapped runtime, and absence of unintended coupling to obsolete install paths or legacy tool identities
- when a refactor changes install layout, runtime roots, or vendored dependency handling, update those runtime-contract tests in the same change
- do not modify system-provided Codex skills in place as a normal customization path
- when a system skill is missing a dependency, validation helper, or local convention, solve that through a project-local wrapper, companion skill, additional checker, or shared rulebook guidance instead of patching the system skill itself
- for the system `skill-creator` validator, use the shared environment and recovery commands in [Skill Validation](./skills/README.md#skill-validation); keep that document as the owner of the interpreter and dependency setup
- treat edits to system skills as an explicit exception path only when a user directly requests that change and the operational tradeoff is understood
- for repository-managed local skill repository-shape and documentation-ownership rules, follow the canonical repo-level guidance in the repository root [AGENTS.md](./AGENTS.md)

## 3. Secrets Rules

Do not commit secrets in tracked files.

Preferred storage:

- macOS Keychain generic-password references via `keychain://<service>/<account>`
- `op://...` remains acceptable as a legacy fallback, but not as the primary backend for unattended local daemons or scheduled jobs

Preferred resolution order:

1. environment variable
2. `keychain://...` reference
3. `op://...` reference
4. local plaintext fallback in `runtime.local.toml`

Rules:

- never print secret values to stdout/stderr
- never send secret values back to any operator-facing surface
- never include secrets in tests
- never include secrets in committed examples
- if a secret was pasted into chat or logs, rotate it
- never serialize the full runtime config when it contains secret-backed values
- never dump process environment for debugging in production-like flows

Daemon secret-handling rules:

- a long-running daemon should resolve required secrets once during process startup, not on every handled command
- after startup, keep resolved secrets only in process memory
- do not persist resolved secrets back to files, temp files, sqlite, json logs, or launchd logs
- if the daemon invokes child processes, pass only the minimum required secrets through environment variables at spawn time
- do not forward the entire parent environment to child processes unless there is a strong reason and an explicit allowlist
- secret env vars should be treated as ephemeral runtime transport, not as durable storage

Recommended daemon pattern:

1. read config
2. resolve secrets once
3. keep them in an in-memory cache owned by the main daemon process
4. reuse cached secrets from the in-memory runtime bundle instead of re-resolving them on each handled action
5. pass only the minimum secret subset to child workers through an allowlisted env

Implementation checklist for daemon code review:

- the daemon entrypoint should construct a startup runtime bundle before the main loop starts
- per-request or per-event handlers should accept the resolved runtime bundle instead of raw config whenever possible
- `op read` or equivalent secret-backend calls should not appear on the hot path for each handled message
- tests should exercise the listener path and verify that multiple handled commands do not trigger repeated secret resolution
- standalone one-shot worker CLIs may resolve their own secrets, but that must remain separate from the long-running daemon path
- if launchd runs from a copied service root, changes to code, shared modules, or `runtime.local.toml` must be applied with the install/redeploy script, not only with a restart script
- a restart script may only reload the already installed plist and running copy; it should not be assumed to sync fresh code into the service root
- if schedule-bearing launcher config changes, such as LaunchAgent timing or generated plist fields, rerun the install/redeploy path so launcher artifacts are regenerated; restart alone is not enough unless it explicitly rebuilds them

Tradeoff guidance:

- resolving secrets once in the daemon and keeping them in memory is usually a better balance than calling the secret backend on every request
- this is still safer than storing plaintext secrets in tracked or local runtime files
- for local macOS daemons and scheduled jobs, Keychain-backed runtime resolution is the preferred default because it avoids GUI re-authorization prompts
- jobs started from `launchd` or another non-interactive scheduler should use a secret backend that can resolve without GUI prompts
- if 1Password CLI prompts make scheduled jobs unreliable, migrate that runtime path to Keychain or another non-interactive local secret source

## 4. Path and Filesystem Rules

Do not hardcode machine-specific paths in committed code.

Rules:

- do not commit absolute local paths containing home directories, usernames, workstation names, or other machine-specific identifiers anywhere in the repository
- derive project root from script location or env
- support a project-root override via environment variable
- keep runtime data inside the project unless there is a strong reason not to
- if a daemon deploys code elsewhere, still point config and data back to the project root
- for local tools and skills, prefer project-root-relative config paths such as `scratch/` or `data/` instead of absolute home-directory paths
- when a workflow intentionally saves primary artifacts into an external knowledge vault, synced directory, or other non-project destination, it may use absolute destination paths in `runtime.local.toml` and generic absolute placeholders in `runtime.example.toml`, but that must be documented as an explicit exception instead of becoming the silent default for unrelated tools
- for temporary and staging artifacts, prefer one shared project-local scratch root such as `scratch/` rather than creating many sibling `tmp/` or per-tool temporary folders across the repository
- when a tool needs its own temporary area, place it under the shared scratch root, for example `scratch/<tool-name>/`, so periodic cleanup can happen by cleaning `scratch/` alone
- store disposable diagnostics for cross-project Playground skills under Playground’s `scratch/codex-skills/<skill-name>/`. Keep persistent operational records in the owning project’s `data/` directory
- for file-producing workflows that save into external, synced, or otherwise race-prone storage, finalize the artifact in staging, perform one destination write, then immediately read the destination back and verify the saved state before continuing; do not burn retries on blind rewrites against an unverified write result
- when a workflow has a canonical index or metadata layer for discovery, use it as the default retrieval path and reserve broad filesystem scans for unavailable, broken, or provably stale index states
- when a workflow separates indexed metadata inspection from full artifact reads, prefer the metadata layer for discovery and narrowing, then open only the shortlisted full artifacts for detailed verification or editing
- when a knowledge workflow produces an evaluative or rewritten artifact from a note corpus, keep retrieval and narrowing as an explicit intermediate step before the final rewrite; do not jump from a broad corpus query straight to a polished output without a documented evidence-shortlisting pass
- when indexed retrieval and final narrative output are separated, treat the retrieved notes, snippets, or shortlisted artifacts as the evidence set for the rewrite and keep any broader filesystem exploration as an explicit fallback path rather than a silent parallel source

Recommended env override:

- prefer a project-specific `*_PROJECT_ROOT` variable name
- keep one project-local `data/` root with predictable subpaths for databases, exports, sessions, scheduler logs, and cached inputs

Git rule:

- ignore the whole `data/` directory

## 5. Logging Rules

Logs must stay inside the project, not inside opaque service folders.

Recommended logs:

- `data/launchd/<job>.startup.log`
- `data/launchd/<job>.stdout.log`
- `data/launchd/<job>.stderr.log`
- `data/launchd/<job>.last_attempt.json`

Rules:

- logs must not contain secrets
- logs must not contain absolute private file paths when avoidable
- for scheduled jobs, keep a separate machine-readable last-attempt audit artifact with start time, finish time, status, and concise context; overwrite it on each run instead of accumulating unbounded history there
- publish the new run identity and starting audit as the first audit write of the new run, before diagnostics from any participant, including launcher, supervisor and worker, and before potentially blocking initialization; keep any unresolved previous supervisor receipt recoverable with its identity and values unchanged until retained storage accepts it, without accumulating unbounded history in the last-attempt artifact
- correlate worker and supervisor receipts by run identity; preserve timeout, external cancellation and failure as distinct outcomes, including the reason and signal when available, and never apply another run's receipt
- preserve the first failing phase, exit status, safe command metadata and relevant redacted diagnostics before cleanup; record recovery and health checks separately so later success cannot overwrite the original failure or establish success of the failed experiment
- for non-daemon jobs, last-attempt audit logs must include the configured total timeout, current phase, and terminal status on timeout
- logs must not contain raw external-provider updates or full sensitive request payloads
- log command metadata, not full sensitive payloads
- for local tools and skills, prefer one append-only log file per tool unless per-run log separation is operationally necessary
- when a tool supports multiple execution engines or many available variants, log the chosen engine and selected result by default; emit the full variant list only on explicit request or in a dedicated diagnostic mode
- for each logged fact, prefer exactly one canonical log representation; avoid writing both a derived summary block and the original structured payload unless both serve distinct operational needs
- orchestration layers should reuse structured routing, engine, and selection diagnostics from the underlying tool that made the decision instead of inventing a second local schema
- when replaying from cached or preexisting artifacts, recover engine or selection metadata from the original producer's persisted logs or metadata if available; only synthesize fallback values when no canonical source exists, and label such values explicitly as fallback
- do not log convenience placeholders such as `unknown`, `existing-*`, or stub engine names when the real value can be recovered from an upstream source of truth with reasonable effort
- for stored operator-event summaries, keep only the minimum actor, command, timestamp, and payload-size metadata needed for support and auditing unless a stronger product need is documented

## 6. Command Surface Rules

Rules:

- normalize only deliberately supported command invocations
- readiness of a new or changed public capability includes its discoverability and supported invocation in the project's designated help and operator documentation; examples must match the supported interface; intentionally private implementation entrypoints do not become public documentation requirements
- ambiguous free-form input must not trigger execution
- only allow command execution from explicitly authorized callers or contexts
- access-control helpers for command execution must fail closed when the required allowlist or authorization config is empty
- if command execution is disabled for a surface, receiving inbound events must not silently trigger the underlying worker path anyway

## 7. Authorization and Access Rules

Rules:

- support separate auth modes when different capabilities or trust boundaries require them
- make the default auth mode explicit in config
- choose the least-privileged mode that can actually perform the requested operation
- document capability differences between auth modes in the project-local operator docs instead of assuming operators will infer them

## 8. Incremental Ingestion Rules

Rules:

- define explicit incremental modes when a workflow supports historical load, latest-window inspection, and fetch-only-new updates
- never duplicate already stored records
- when syncing, skip existing records by primary key and stop cleanly at the known-history boundary where the mode requires it
- keep sync state per source
- support multiple sources in one run when the workflow allows it
- operator-facing defaults may come from config, but explicit runtime overrides must win for that run
- for long-running ingestion, commit database writes in batches instead of one row at a time
- distinguish between a shared run budget and a per-source cap:
  the shared budget limits total work in one run, while the per-source cap limits how much one source may consume before the next source is considered
- when multiple sources are requested, process them in the explicit order given by the operator or config
- if a shared run budget is used, stop the run cleanly when the budget is exhausted rather than overrunning it silently
- keep batch size and total run budget as separate knobs; they solve different problems and should not be conflated

## 9. AI Processing Guidance

- before freezing analysis inputs, satisfy the project's input-readiness contract for the requested scope and verify the required output is available to the next stage; a missing or disabled required stage is a configuration/readiness issue, handled under the declared stop/degraded policy; do not invent dependencies on unrelated pending data or bypass shared resource limits
- when resuming from frozen inputs or a manifest/checkpoint, preserve that input version; rerunning prerequisite processing must not silently change it; any rebuild follows the project's explicit policy and consistently invalidates results/artifacts that are no longer compatible
- choose intermediate representations for large or multi-stage inputs according to the task contract, using bounded hierarchical processing where needed; summaries are appropriate only when they preserve the information required by that contract
- apply the [cross-stage preservation contract](#workflow-state-and-entity-model) when choosing or transforming AI inputs and outputs
- do not mix unrelated sources inside one AI batch if source-level context matters
- include lightweight provenance in prompts when it improves quality, such as source name, sender identity, timestamp, and message id
- if per-source AI results are independently readable, emit them progressively and send a final status summary only when something failed or was skipped
- structure prompts for cache-friendly reuse:
  keep the longest stable instruction and format prefix identical across repeated calls, and append variable payload later
- avoid putting highly variable metadata at the very start of a prompt when prompt caching matters
- treat token usage as an observable production metric:
  log input tokens, cached input tokens, output tokens, total tokens, latency, model, stage, and status for every AI call
- state the pricing basis and units for cost estimates; use measured usage and applicable model/service rates, preserve unknowns or conditional bounds for incomplete data, and distinguish estimates from provider invoices
- optimize batch sizes using measured token usage and latency from real runs, not only record counts
- when batching large inputs, preserve quality by keeping the batch format and rubric stable while varying only the content payload
- for advisory, evaluative, or rewrite workflows such as resume reviews, career guidance, strategic assessments, or profile packaging, never invent missing facts, metrics, budgets, role scope, dates, or outcomes to make the output read better
- when an advisory workflow needs a stronger claim than the provided evidence supports, downgrade the claim, label it explicitly as inference, or convert it into a follow-up question instead of synthesizing a confident-looking fact
- in evaluative rewrites over human-provided career or profile material, keep a visible separation between confirmed facts, inferences, and requested follow-up data so a polished narrative cannot silently overwrite uncertainty

This section also applies to any workflow that downloads attachments, extracts text, or runs AI enrichment over stored artifacts.

## 10. Export Rules

For CSV exports:

- use `;` as the delimiter

Rules:

- support explicit time- or count-based export scopes when the source data model makes that meaningful
- if a lower bound is set and no upper bound is provided, document whether export continues through the newest stored record
- when multiple sources are exported, keep source boundaries explicit in the produced artifacts
- deliver generated artifacts through the intended operator surface rather than by exposing local machine paths

Avoid exporting:

- absolute local file paths
- secrets
- internal debug paths

## 11. Security Hardening Rules

Never send raw subprocess `stdout/stderr` directly to an operator-facing surface such as a chat surface, CLI passthrough, webhook response, or UI error panel.

Rules:

- build user-facing replies from a whitelist of safe fields
- redact file paths where possible
- redact bot tokens and similar credentials in error output
- sanitize OCR errors before storing or returning them
- sanitize transport- or API-specific errors before returning them to an operator surface
- when transport formatting matters, set the formatting mode explicitly instead of relying on plain-text rendering
- prefer one formatting mode per program path, usually HTML or MarkdownV2, and use it consistently
- escape or sanitize user- and model-generated text before wrapping it in transport-specific formatting markup
- do not rely on prompts alone for transport readability; apply post-processing when message structure must be stable
- keep transport-specific presentation rules in post-processing code when possible, and keep prompts focused on semantic structure
- if a reply mixes generated prose and structured blocks, enforce spacing, headings, and list density in code rather than expecting the model to reproduce them exactly

Database safety:

- use parameterized SQL only
- do not interpolate user-provided strings into SQL
- do not accept SQL identifiers such as table or column names as free-form strings; use fixed constants or a narrow allowlist when dynamic identifiers are truly required

Nullability convention:

- for optional database fields, store missing values as `NULL`, not as empty strings `""`
- apply this consistently to ids, usernames, display names, signatures, local paths, mime types, OCR text, and similar optional string fields
- only use empty strings when an empty string is a deliberate business value, not a placeholder for absence

Stored data minimization:

- store minimized metadata instead of full raw provider payloads when possible
- avoid storing full raw inbound-event or provider-payload bodies in logs
- store only what is operationally needed

## 12. Daemon and Service Rules

Use a system-managed background process for reliable command handling.

For macOS:

- use `launchd`

Rules:

Deployment shape:

- committed plist/templates must not contain machine-specific paths
- templates may contain placeholders
- installer may render runtime-specific paths locally
- service bundle may live outside the repo
- but config and data should still point back to the project
- prefer one deployment shape:
  - keep the executable runtime bundle in a copied service root such as `~/Library/Application Support/<service_name>`
  - keep canonical config, databases, exports, and logs under `project_root/data/` and `project_root/config/`
  - let the service root execute code, but make it consume project-root data and project-root logs
- when a service root is used, pass the project root explicitly through an environment variable if the launcher needs project-local logs, data, or config-adjacent paths
- treat project-local scheduler logs as canonical operational evidence and service-root-local logs as disposable staging at most
- do not treat service-root-local scheduler logs as canonical if the same workflow already has project-local logs; prefer deleting or ignoring the service-root copies to avoid split-brain debugging

Lifecycle operations:

- define one supported installation and deployment path under [Prefer Established Solutions](#prefer-established-solutions); use native commands or declarative configuration, adding a project script only for required coordination they do not provide
- for copied project runtimes that require a deployment script, keep one canonical script that syncs code and effective local config when needed, regenerates runner scripts and rendered launcher artifacts, and reloads or bootstraps the launcher
- keep restart as a narrower operation than redeploy:
  - restart may reload an already installed plist or process
  - restart must not be assumed to sync fresh code, fresh config, or regenerated launcher artifacts unless it explicitly does so
- after code changes, reinstall or redeploy the service bundle before the narrower restart or bootstrap step
- after changing shared runtime modules or their imports, identify every directly or transitively affected installed consumer, including services that dynamically import another project's source while using their own copied runtime
- redeploy each affected copied runtime through its canonical installer; installers must include the complete transitive dependency set, not only the shared package imported directly by the application
- before declaring the change deployed, compare installed modules with their canonical sources and run import and bounded smoke checks with each consumer's actual interpreter and working directory, including dynamically loaded integrations; check the loaded service and fresh startup diagnostics as well
- record which consumers and runtime paths were verified and which external effects remain untested; use isolated fixtures for import/delivery checks unless a live external action is authorized

Runner and launcher discipline:

- keep runner scripts thin:
  - resolve the interpreter explicitly
  - set only the minimum required environment variables
  - delegate business behavior to the canonical CLI, module entrypoint, or main script instead of re-encoding defaults in shell
- keep scheduler command lines thin and config-driven; do not duplicate business defaults in multiple shell scripts
- scheduled and background jobs must run with an explicit interpreter/runtime path when runtime dependencies are interpreter-specific
- when moving a workflow under `launchd` or another scheduler, verify the real launcher environment end-to-end instead of assuming the interactive shell environment matches it
- validate the deployed runtime with the actual launcher entrypoint:
  - check the chosen interpreter or binary path
  - check that required dependencies are available in that runtime
  - check that config, secrets, and project-root resolution work from the deployed service bundle
- if a non-daemon scheduled job needs helper processes such as wake or idle inhibitors, launch them as children or sidecars tied to the real worker lifetime rather than as detached background processes
- if a runner introduces helper processes around a one-shot job, the runner must own their cleanup path as part of normal exit and timeout exit

Operational reliability:

- for infrequent scheduled analysis on macOS, prefer a scheduler like `launchd` over introducing a second always-on AI daemon
- for long-polling listeners, scheduled jobs, and external API integrations, treat transient network failures as an operational condition, not an automatic process-fatal error
- if a timeout or short-lived transport error is safe to retry, prefer bounded retry with a small backoff for one-shot external calls
- for interactive or scheduled external API calls, 2-3 retry attempts is a good default starting point for timeout and other short-lived transport failures
- if a timeout happens inside a long-running listener loop, prefer logging and continuing the loop over exiting the whole daemon
- reserve process-fatal exits for persistent misconfiguration, invalid credentials, schema problems, or non-retryable API failures
- processes that are not intended to behave as daemons must have an explicit wall-clock TTL
- every one-shot CLI, scheduled job, migration, sync, export, digest, batch worker, or other non-daemon process must define a maximum allowed runtime
- the timeout must be a wall-clock timeout for the whole run, not only per-request or per-step timeouts
- keep the timeout value in config, not hardcoded in code, unless an external tool forces a fixed limit
- use consistent units for config timeouts across the repository; prefer `*_timeout_seconds`
- soft in-process timeouts, coroutine cancellation, library-level request timeouts, or retry limits do not by themselves count as sufficient TTL enforcement for non-daemon jobs
- enforce the hard TTL at the outermost process boundary so a stuck cleanup path, pending async task, or library-level cancellation failure cannot leave the job alive indefinitely
- when a process exceeds its TTL, terminate it as failed instead of letting it remain stuck in a `running` state indefinitely
- a timed-out run must write a final machine-readable status such as `failed` or `timed_out` before exit whenever possible
- timeout expiry must be visible in project-local logs and last-attempt audit artifacts
- non-daemon jobs must not rely on operator wake-up, manual restart, or host sleep/resume behavior as a substitute for bounded runtime
- if a non-daemon job can block future scheduled runs while still marked as active, enforcing TTL is mandatory, not optional
- if a workflow intentionally runs without a TTL, document why it is a daemon and what health or liveness mechanism replaces the TTL
- prefer one total run timeout first; add per-step timeouts only when they solve a distinct operational problem
- keep retry budgets bounded inside the total TTL; retries must not extend runtime without limit
- if the process invokes child processes or external tools, ensure the parent timeout also causes the child work to stop
- if a timed-out run may have spawned children, terminate the whole process group or equivalent owned runtime subtree rather than signalling only one PID
- design timeout cleanup so helper processes, open lock holders, and other child runtime state cannot survive the parent timeout and block the next scheduled run
- if graceful shutdown is possible, log timeout context such as current phase, current source, and elapsed time before exit
- prefer one stable and distinguishable exit code for forced timeout so scheduler and operator logs can tell timeout apart from ordinary application failure
- for scheduled jobs, record the configured timeout and the last known phase in `data/launchd/<job>.last_attempt.json`
- after a forced timeout, verify that the scheduler no longer considers the job running and that the next launch can start a fresh process without manual cleanup
- before considering a scheduler migration complete, perform at least one real trial run through the scheduler itself and confirm:
  - startup log exists
  - stdout/stderr are sane
  - exit code is successful
  - the expected side effect of the job actually happened
- for non-daemon jobs with hard TTL, also perform at least one forced-timeout trial and confirm:
  - terminal status is `failed` or `timed_out`
  - no stale process or lock holder remains
  - the next scheduler-triggered run starts cleanly
- for machines that may sleep, validate both the scheduler path and the wake/resume behavior separately; a healthy job definition is not enough if the host never wakes in time

The macOS `launchd` bullets are platform-specific examples. The broader rule is to use a real system scheduler or service manager, keep deployed runtime verification explicit, and treat redeploy and restart as separate lifecycle steps when they are not the same operation.

## 13. Test Rules

Before shipping changes, run the applicable verification below and all mandatory project checks.

Minimum expectations:

- command parser tests
- config parsing tests
- secret resolution tests
- security redaction tests
- output-format tests for every user-facing artifact format the project emits
- derived-artifact tests for extraction, OCR, enrichment, or other secondary content-generation paths when those exist
- runtime lifecycle tests for installer, redeploy, restart, scheduler, or service-manager flows when those exist
- multi-source behavior tests when the project can process more than one source, channel, tenant, or input set in one run

Use the subset that matches the project. For example, a local skill may not need output-format or service-lifecycle tests, while a daemonless automation may not need scheduler or service-manager coverage; but every listed capability that does exist should have corresponding tests.

Rules:

- every new command nuance should have a parser test
- functional tests should primarily verify current behavior and public contracts; keep supported backward-compatibility cases distinct, without making historical algorithms or prompts accidental dependencies of current-behavior tests
- prompt tests must verify transmitted data, structure and application behavior without depending on instructional wording, prose headings or formatting; use model evaluations for semantic compliance. Apply this to assertions, fixtures, helpers and mocks; do not parse payloads through editorial headings. Keep exact matching for explicit literal contracts, fixture markers and security boundaries. Preserve the original guarantee when replacing a check, and report any remaining semantic coverage gap.
- fixture updates must preserve independent behavioral assertions rather than hide regressions; remove obsolete tests only after verifying that required coverage survives elsewhere
- a passing test count does not establish semantic completeness; use the distinct code, semantic-quality, resource and runtime evidence gates below for the claims they actually cover
- every new config nuance should have a config test
- every security hardening rule should have at least one regression test
- when a project defines a canonical project-local virtualenv for tests, install dependencies and run the suite through that environment instead of the system Python
- before running tests that change dependency owners or mocks, establish isolation independently of those substitutions: a stale or missing mock must fail before accessing operator data, real secret backends or unintended external systems; explicitly select permitted resources for integration tests and retain their intended coverage
- use a controlled clock when testing time-dependent business decisions such as retention, expiry and calendar boundaries; keep fixture timestamps and the clock used by the exercised path consistent, and cover the relevant boundary cases without weakening the production time policy
- before repairing a failed check, distinguish a change-induced regression, a pre-existing product or fixture defect, and an environment restriction; use a discriminating probe or baseline reproduction where needed, keep fixture-only corrections explicit, and preserve the original assertion's behavioral requirement
- for packaging or runtime changes, identify material differences between the checked environment and its delivery target: declared build inputs and artifacts, cold/warm caches, first initialization, launcher, identity and network path; use the nearest bounded check of the relevant difference rather than treating checkout, warm-start or loopback success as target proof; unchanged conditions retain applicable evidence, without requiring a full rehearsal for every deployment or granting new runtime permissions
- before repeating a costly check, inspect its previous process/session handle; if cancellation is needed, use the supported stop mechanism and confirm terminal status before relaunching; a stop request, silence or an observation timeout does not prove exit; identify intentional isolated parallel runs explicitly
- within a TDD cycle, run tests of the changed behavior; before closing a step, also check direct consumers of the changed contract; completing a small step alone does not require a full regression run
- run the full applicable code regression suite at designated integration checkpoints, before committing code and before code release, and after a coherent change with broad or uncertain impact, such as shared runtime, schema compatibility, authorization, process lifecycle, dependencies, or test configuration; distinguish this gate from model evaluations and resource measurements; explicit mandatory project checks take precedence

Choose verification by the meaning and impact of the change, not its file extension:

| Change | Applicable verification |
| --- | --- |
| Documentation presentation without a semantic change | Structure, links and affected examples; this alone does not require repeating code regression unless project policy requires it. |
| Skill instructions or behavioral rules | Fresh application to affected and neighboring scenarios; distinguish self-application from independent evaluation and state what remains unverified. |
| Application model or prompt behavior | Fresh executions of selected model-evaluation cases against the changed behavior; stored outputs and deterministic mocks do not establish current model quality. |
| Code behavior | Changed-behavior tests and direct consumers; apply the full-regression gates above. |
| Expected or uncertain resource impact | Corresponding measurements under stated conditions; functional tests do not substitute for resource evidence. |

- when calling for a full check, name the suite type, applicable scope and integration/acceptance/release boundary; do not interpret "full suite" as every available deterministic, model and resource test on every edit
- record the checked scope, revision and relevant inputs, code, settings and runtime conditions; reuse successful evidence while these remain applicable and no new risk appears, rerunning affected checks after relevant changes; an unrelated edit does not by itself invalidate all prior evidence
- fresh model runs and other costly or external checks remain subject to their existing authorization and budget boundaries; if required verification cannot run, record the gap and leave the corresponding acceptance condition unverified rather than treating another check as a substitute

## 14. Documentation Rules

Before adding or relocating engineering documentation, name the operator action or recurring agent decision it supports. Use its existing canonical owner and update or merge the explanation there. Internal changes do not require new README or AGENTS text while their documented contracts remain accurate. Keep execution history in local execution records, following the contract below; operational guidance owns the implemented system.

In setup and operational documentation, describe supported behavior, configuration,
operator procedures, recovery and material limitations.

Keep maintained documentation focused on requirements, decisions, supported
behavior and reusable procedures. Store task-specific progress, execution
history and results in designated execution records.

Transfer findings into maintained documentation as lasting guidance under
its existing canonical owner. Include execution-specific details only when
needed to identify an artifact, explain a maintained decision, or perform
a documented operation, verification or recovery step. State their purpose
and omit unrelated task history.

Before handing off changed documentation, including intermediate drafts, read changed
sections in context and new documents in full. Check their operational purpose,
duplication, accuracy and separation from execution history. Preserve required evidence
before relocating history and verify affected links. Repeat only checks affected by
later edits.

Include an exact date, version, hash, run ID or artifact path only when it supports
identification, verification, recovery or safe cleanup; make that operational purpose
clear. A successful past check is not a standing guarantee of system behavior.

Before removing execution history, preserve needed evidence in local records and
retain reusable constraints and recovery instructions under their canonical owner.

### Implementation Plans and Execution Records

- Implementation plans own goals, scope, accepted decisions, dependencies, executable steps, recovery and acceptance criteria. Update affected requirements in place when decisions change. Keep plans self-contained for reuse without local execution records.
- Execution records belong under the project's Git-ignored `data/implementation/<plan-file-stem>/`: `state.md` owns the current execution position; `journal.md` owns chronological history. A project may define another deterministic mapping in AGENTS.md. Do not create a separate active index or evidence directory by default.
- Create execution records when resumable execution begins, or when migrating existing history; drafting a plan alone does not require them. Small self-contained tasks do not require a separate plan or journal.
- State records the plan path and relevant revision, current step, last verified result, unmet checks, blockers, approvals and their scope, consumed attempt budgets, uncertain external operations and identifiers, and the exact next action. Update it after material progress and before interruption. Update current execution facts in place. Move superseded execution facts to the journal when needed for continuity; do not accumulate obsolete statuses or next actions in state. Read it on resume, compare it with current code/configuration and reconcile drift before dependent actions.
- Journal entries record intent, action, result and conclusion, including failures, denials, cancellation and uncertain outcomes. Keep necessary evidence excerpts and references there, without secret values. Record consequential external intent/identity before execution and reconcile uncertain effects before replay.
- Requirements belong in the plan; current execution facts belong in state; past attempts belong in the journal; supported operations belong in operational docs. Do not maintain parallel current-status lists or use chat history as the only resume context.
- Commit operational contracts and plans that remain a maintained source of requirements, accepted design or reusable procedures. Keep temporary task plans and working drafts in the project's designated ignored workspace. Approval of a task plan alone does not require publishing it as permanent documentation. Do not commit implementation state or journals unless explicitly requested by the user. Local records are durable working data, not scratch; do not delete them during routine cleanup. Document ownership, access, backup/transfer responsibility and retention in the project's storage owner.
- A new clone does not contain ignored records. If records are missing or stale, reconstruct required state through code and applicable observations, recording unavailable evidence honestly. Never infer completion or permission from missing history. Transfer local records separately when continuity across machines is required.
- Completed plans retain the final accepted solution and a concise acceptance summary with unverified requirements and approved limitations. Remove execution chronology, transient identifiers and obsolete intermediate decisions; preserve practical requirements, examples, checks and recovery instructions. During conversion, preserve and verify the original history locally before removing it from the plan. Git history need not be rewritten.

README must explicitly document:

- how to configure secrets
- how to run the main entrypoint or service
- whether a listener, daemon, scheduler, or one-shot runner is required
- how to install, redeploy, restart, or rerun the relevant runtime path
- where logs live
- the supported invocation forms on the exposed operator surface
- the default target or source config format when the project has one
- the differences between adjacent modes that could be confused by operators

Documentation safety rules:

- do not use absolute local filesystem paths in committed docs
- do not mention home directory names, machine-specific usernames, or workstation-specific paths in committed docs
- prefer relative paths, generic placeholders, or env variable names in documentation examples
- if a project has a documented external-destination exception, keep committed examples generic, for example `/absolute/path/to/...`, and explain that the absolute form is intentional because the real artifact root lives outside the repository

Repository-wide safety rule:

- the same no-machine-specific-path rule applies to code, configs, templates, scripts, tests, examples, and documentation

## 15. Git Hygiene Rules

Do not commit:

- `runtime.local.toml`
- `data/`
- `scratch/`
- session files
- SQLite databases
- exported CSVs
- downloaded media
- temporary launchd output

Before pushing:

- search for machine-specific paths
- search for usernames or home directories
- search for tokens or passwords
- ensure service templates are generic

Commit message rules:

- require commit subjects in the form `<type>: <description>`. Use a lowercase type and a concise English imperative description naming the concrete change; a prefix alone is insufficient. Add an optional `(scope)` only when an established subsystem name clearly improves precision; omit it for cross-cutting changes.
- choose the type by the primary effect: feat, fix, perf, refactor, docs, test, style, build, ci, chore or revert. Use docs/test/style only when changes are limited to documentation/tests/code formatting; accompanying docs and tests retain the behavioral change's type.
- mark breaking changes with `!` and explain the incompatibility in the commit body.

### Commit and Push Discipline

- commit a coherent, verified unit of work, not automatically after every edit,
  test result or plan status update; small commits are appropriate when they carry
  an independently useful change or recovery checkpoint
- commit accepted requirement/decision changes in the plan and relevant operational
  docs with their coherent change; keep transient progress and detailed evidence
  in ignored execution records under section 14, not in status-only commits
- allow independent documentation-only commits when needed for a review,
  handoff, audit trail, incident record or durable recovery; do not postpone
  critical corrections or lose verified progress merely to reduce commit count
- distinguish local commits, pushes and releases: a local commit saves history,
  while a push can trigger CI, deployment or other external effects; inspect the
  target branch's workflow and budget before pushing
- interpret a request to commit as a local signed commit; push only with separate
  authorization or existing authorization that covers the specific push
- before merging, review the history and squash temporary fixups that form one
  logical change; retain separate commits for independently meaningful,
  verified changes; do not rewrite shared or published history without agreement
  and a safe coordination procedure
- determine whether the pending changes meet the target workflow's deployment
  conditions; treat the push as a release action when those conditions are met;
  keep deployment eligibility and change-based CI filtering in the owning
  workflow, without bypassing mandatory security or verification gates
- these guidelines do not override existing test, approval, documentation,
  recovery or emergency-fix obligations, and impose no arbitrary commit-count
  or time-based limit

## 16. Operational Checklist

When creating a new local program, skill, automation, or service, verify:

1. secrets are outside tracked files
2. logs are sanitized
3. operator-facing replies or outputs are sanitized
4. SQL is parameterized
5. runtime data stays in project-local `data/`
6. the runtime has a documented installation, redeploy, restart or rerun path as applicable, using native mechanisms before justified project scripts
7. README explains real startup and runtime behavior
8. tests cover parser, config, security, and export behavior
9. explicit command args override config defaults
10. the real deployed or scheduled runtime path has been reinstalled, redeployed, or otherwise refreshed after code changes
11. every non-daemon run path has an explicit total runtime timeout recorded in config and surfaced in logs or last-attempt audit output

This rulebook is intended to be stricter than convenience defaults. If a future project needs to relax a rule, document why.
