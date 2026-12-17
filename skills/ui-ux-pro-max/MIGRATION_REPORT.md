---
output_family: codex-skill
mixed_pack: false
source_repository_is_collection: true
split_decision: retain-requested-core-as-one-skill
functional_parity_branch: none-within-requested-core
name_collision: none-with-enabled-skills
placement_mode: install-after-conversion
installation_status: installed
source_commit: b8120d26abb98dd435d8fdc47f780e44475b357b
security_verdict: PASS-scoped-core
verification: passed-local-integration-and-structure-checks
---

# Migration report

## Decision and package

The source is one reusable UI/UX skill inside a larger repository collection.
The user selected a repository-managed `codex-skill` and authorized local
installation. `skills/ui-ux-pro-max` owns editable instructions and adapters;
its `runtime/` is a pinned third-party library. The source name is retained.

The user allowed a plugin if separate skills were necessary. The selected core
does not invoke the six companion skills, so a plugin and a split add no required
capability. This package preserves the requested core's modes in one skill.

The package provides its Codex entry, unchanged upstream Python/catalog inputs,
two references, license and provenance inventory, shared-runtime adapters,
installer, local integration tests, and operator/security documentation.
The authoritative editable source is the repository directory;
installed files are derived. See README.md before installation.

## Security and dependencies

The read-only pre-install review returned **PASS for the scoped core in a
trusted project with an authorized output directory**. See SECURITY_REVIEW.md
for evidence chains and coverage. No serious unauthorized action was established.
Catalog code examples are data; execution and file publication remain explicit.

There are no third-party runtime Python/npm dependencies. No package manager,
font downloader, browser driver, mutable URL bootstrap, or updater was added.
The user requested external dependencies stay outside Git, following the local
video-transcribe-skill approach. An external artifact store is unnecessary for
this dependency-free core; the skill's own audited catalogs are runtime source
inputs, not generated installs or dependency caches.

The adapter needs local Read/Bash capabilities; publication also needs Write
within the task's authorized destination. Search needs no web or credentials.
Freshness-sensitive technical facts require separate authoritative verification.
The explicit installer writes only its source local config and selected Codex
destination. Local installation is user-authorized; its current status is
recorded in frontmatter.
Google Fonts remain optional browser resources when a preview is opened.

## Block-level change disclosure

| Source block | Change and reason | Surviving function |
| --- | --- | --- |
| Frontmatter description | Removed the duplicate numeric catalog inventory from discovery metadata; `redundancy`. The detailed inventory remains in the entry body. | Same UI/UX triggers and exclusions, with cheaper discovery. |
| Running the search tool; every command example | Replaced ambient `python` / `python3` / Windows `py -3` fallback with `bash scripts/search.sh`; `surface-mismatch`, `permission-normalization`. The shared local Python policy and outer hard TTL own execution. Windows fallback instructions were removed from the local launcher contract. | All original search/generation flags remain available on the supported workstation runtime. |
| Runtime package layout and catalog pointers | Moved the six Python modules and forty catalog files, byte-for-byte, to `runtime/`; updated one entry path and the Quick Reference's two catalog pointers; `naming-or-packaging`. Corrected the token-export description: its Python implementation does not require the companion token compiler. Added a manifest and license. | Same sibling imports, relative catalog loading and standalone token export, with auditable provenance and no source-code patch. |
| Project boundaries and generated artifacts | Made existing tokens, project rules, agreed product scope, and dependency authorization explicit; `permission-normalization`. Generated Master/page files and `must_have` labels remain recommendations under those owners. | Original design-system, page override, persistence and token capabilities remain available. No output mode was removed. |
| Preview destination and Google Fonts | Require an absolute authorized output directory in the Codex workflow; disclose font contacts before opening HTML; `permission-normalization`. The original CLI's temporary preview fallback remains implemented. | Preview generation and offline system-font fallback remain available; no automatic browser opening was introduced. |
| Stack/standards guidance | Added verification against actual dependencies and current official documentation before version/conformance claims; `freshness-gating`. | Catalog guidance remains usable without treating its dates/defaults as current proof. |
| Source development tests and fixtures | Kept them in the pinned source snapshot, outside the installed runtime; `naming-or-packaging`. Added integration tests for the changed invocation/install contract. | Runtime features and integrity validator remain; no claim that the full upstream development suite is bundled or reproduced. |

No functional block of the selected core was deleted. The priority table,
queries/retry/fallback contract, intake, concrete examples, dials, RTL and locale
options, JSON/Markdown/ASCII outputs, CSS/DTCG tokens, persistence, page overrides,
preview, and delivery references remain usable. The full source snapshot is
retained for comparison.

The companion brand, banner-design, design, design-system, slides and ui-styling
skills, npm CLI, gallery, demos, upstream hooks and platform configuration were
not imported. They are outside the requested core, not silently disabled core
features. Source Python comments/docstrings may retain upstream product names;
they are preserved provenance, not instructions to use another agent platform.

## Verification and limitations

- Four local integration tests passed: domain/stack/no-match behavior;
  persistence, CSS tokens, preview and overwrite protection; parser rejection,
  forced timeout and recovery; isolated install/refresh, common-helper execution,
  local-config linkage and tamper refusal without replacing a working target.
- The system skill validator passed using the repository's shared validation
  environment. Shell syntax validation passed.
- Upstream integrity validation passed for twelve search domains, twenty-three
  stacks, and reasoning data. Runtime and catalog bytes match the pinned source;
  the reference-path-only adaptation is disclosed in the manifest.
- Semantic self-application checked focused UI repair versus new visual
  direction, existing token ownership, unsupported/empty results, dependency
  suggestions and offline preview. This was self-review, not independent agent
  evaluation or a rendered assessment of the user's website.

The integration tests use automatically removed isolated scratch fixtures.
They do not grant permission to install or publish elsewhere. The canonical
installer provides the separately authorized user installation path.

The source's generated Master includes illustrative CSS and a legacy
`design-system/pages/...` header pointer; actual persisted paths include the
project slug. Follow the returned persistence metadata and SKILL.md retrieval
paths, reconcile CSS with existing tokens, and validate a real rendered screen
before adopting the design. This conversion preserves the generator; it does
not certify every catalog recommendation or generated CSS example.

The repository package includes its catalog and provenance inputs, and the
existing skill catalog links to its local documentation. README.md owns the
maintenance procedure for instructions, shared-runtime compatibility, reviewed
upstream updates and necessary defect patches. Refresh the installed copy
through the canonical installer after source changes. No external dependency
download or daemon action is required.
