---
verdict: PASS
method: read-only-static-review
target: ui-ux-pro-max-core
source_commit: b8120d26abb98dd435d8fdc47f780e44475b357b
host_assumption: trusted-local-project-and-authorized-output-directory
---

# Pre-install security review

**PASS for the selected core skill under the stated host assumption.** This is
not approval of the repository's other skills, npm CLI, hooks, website, or demos.
No concrete serious unauthorized boundary crossing was established in scope.

The snapshot was downloaded on the user's explicit instruction, before this
read-only review. Target instructions were treated as evidence. No target code,
snippets, installer, or configured tool ran during the review. Subsequent local
runtime verification belongs to conversion validation, not this static verdict.

## Behavior and evidence

- Entry and selection: source `SKILL.md:11-15,58-76` scopes UI work, chooses local
  search, and prohibits package/OS installation or overriding repository rules.
  The converted entry preserves this scope and adds explicit dependency,
  canonical-design-owner, and freshness boundaries.
- Data access: `runtime/scripts/core.py:15-16,26-132,646-661,1085-1194,1299-1341`
  chooses fixed bundled catalog paths. Query text affects matching, not a file
  or network destination. Imports across all six runtime Python modules were
  statically inspected; they use stdlib and local sibling modules.
- Rule application: `runtime/scripts/reasoning_contract.py:67-123` parses JSON
  through a closed grammar. It produces recommendation fields; it does not
  evaluate Python or execute catalog snippets.
- Writes: `runtime/scripts/search.py:228-245` delegates explicit generation flags
  to `runtime/scripts/design_system.py:1514-1534,1560-1695`. Project/page slugs
  become single path segments. Persistence uses exclusive publication by
  default; `--force` replaces existing files. The explicit output directory is
  a filesystem capability, not a sandbox. Inspect pre-existing directory
  symlinks and use only a trusted, authorized destination.
- Preview: `runtime/scripts/preview.py:47-81,113-235,524-569` escapes HTML text
  and attributes, restricts CSS color/font inputs, and writes static HTML.
  Opening it may contact `fonts.googleapis.com` / `fonts.gstatic.com` for
  public font assets. No browser opening occurs automatically. Remote fonts
  are optional browser resources, not dependencies of the local Python search.
- Local adaptation: `scripts/search.sh` delegates process limits to the shared
  TTL owner; `scripts/dispatch.py` selects an already installed Python and
  executes the fixed reviewed script with argv, without shell interpolation.
  `scripts/install_runtime.py` verifies inventory and hashes, stages replacement,
  copies trusted internal common helpers, and links the source local config.
  It performs no fetch, package installation, hooks, or background activation.

## Coverage and limitations

The core snapshot contains 90 regular UTF-8 files, including development tests
and fixtures; no symlinks, special files, or opaque binaries were found in that
bundle. Review covered the skill entry, both references, all runtime-module
imports and effect sites, surrounding read/write/render/rule-application code,
and catalog structure/provenance. This is not a line-by-line correctness review
of every catalog recommendation or every development test.

The delivered manifest identifies 49 runtime/reference/license inputs. Python
code and catalogs retain upstream bytes. One reference has only path changes.
Developer tests remain available in the original snapshot, outside the installed
runtime. Other independently packaged skills in the repository were discovered
but not reviewed or included; the selected core does not delegate to them.

The host must keep skill code and its manifest trusted. The wrapper does not
provide OS isolation, prove accessibility compliance, or validate product fit.
The shared common helpers are trusted repository inputs, copied by the installer
with their canonical policy files. No credentials or external service are needed.
