# UI/UX Pro Max for Codex

Local UI/UX search and design-system recommendations adapted from
[Next Level Builder](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill).
The reviewed upstream revision and SHA-256 inventory live in
`config/upstream-manifest.json`. [LICENSE](LICENSE) retains upstream attribution.

This package contains one skill. The upstream brand, slides, banner, design,
design-system, and ui-styling skills are independent and are not prerequisites.
The npm installer, gallery, demos, platform hooks, and plugin configuration are
not part of this package.

## Installation

`skills/ui-ux-pro-max/` is the editable repository owner. From repository root,
install or refresh its derived Codex copy with:

```bash
bash skills/ui-ux-pro-max/install-local.sh
```

The installer verifies the audited runtime inventory before replacing a target.
It copies to `${CODEX_HOME:-$HOME/.codex}/skills/ui-ux-pro-max`, includes the
required canonical `common/` helpers, and links the source's local config.
Rerun the same installer to refresh; edit the source rather than the installed
copy. Run it from source, never the installed copy. Verification of inputs and
staging precedes replacement; a failed promotion restores the previous target.

The installer downloads nothing. The core uses Python's standard library.
There are no required npm or pip packages, wheel archives, font binaries, or
browser drivers. A compatible installed Python must already exist; the shared
`common/config/python.toml` policy owns interpreter requirements and selection.
Missing Python or common inputs cause a clear failure, without system changes.

Unlike video-transcribe-skill, this skill has no external runtime dependencies
requiring an audited artifact store. Its CSV/JSON catalogs are source inputs
of the skill itself. They remain bundled, including their provenance metadata.
If dependencies are introduced later, keep their generated installs and binary
artifacts outside Git, retaining reviewed pins and checksums as the user requires.

## Run

From the skill directory:

```bash
bash scripts/search.sh "keyboard focus modal" --domain ux --json
bash scripts/search.sh "chip badge overflow" --stack html-tailwind --json
bash scripts/search.sh "internal analytics dashboard" --design-system --density 8 --json
```

From another directory, call the quoted absolute path to `scripts/search.sh`.
Source discovery uses the script location or `CODEX_PLAYGROUND_PROJECT_ROOT`,
never shell cwd. An installed copy uses its deployed common helpers.

Read [SKILL.md](SKILL.md) for all modes: focused searches, stack guidance,
RTL filtering, design dials, JSON/Markdown output, CSS/DTCG tokens, persistence,
page overrides, and HTML preview. Always provide an absolute authorized
`--output-dir` for persistence or preview in the Codex workflow. Existing files
remain untouched unless `--force` is explicitly authorized.

This is a one-shot CLI, with no listener, daemon, scheduler, or credentials.
The launcher enforces the configured total timeout through the shared process
supervisor, including interpreter selection. Shared termination grace follows
expiry. Host sleep interrupts the run. The effective timeout appears on stderr;
normal diagnostics also use stderr. There is no persistent log or hidden state.
Search results go to stdout; only explicitly requested files are persisted.

Copy the full `config/runtime.example.toml` to `config/runtime.local.toml` for overrides.
The example owns supported settings. Local config stays outside Git and remains
editable only at source. Do not bypass the launcher for ordinary task execution.

## Applying results

Use the existing project design system as the canonical owner. Generated files
are proposals until reconciled with it. Catalog `must_have` rules do not add
features to the agreed scope. Reuse project dependencies before considering
fonts, animation, chart, or icon libraries.

The search process makes no network requests. Opening a generated preview can
request Google Fonts; disclose this before opening it. Font names and links in
results do not mean fonts were downloaded or installed. Offline fallbacks remain
available. Verify current stack behavior and applicable standards before making
compatibility or accessibility-conformance claims.

## References and maintenance

- [Quick reference](references/quick-reference.md) indexes the ten rule categories
  for web, desktop, and stack-independent checks.
- [App rules](references/pro-rules.md) owns the native/mobile delivery checklist.
- [Security review](SECURITY_REVIEW.md) defines the reviewed scope and assumptions.
- [Migration report](MIGRATION_REPORT.md) records adaptations and exclusions.

Do not refresh upstream inputs automatically. Review a new pinned revision,
compare its behavior and source inventory, then update the manifest together
with the approved runtime files. Never regenerate hashes merely to accept an
unreviewed or failing input. Upstream development tests remain in the source
snapshot; the installable package carries runtime inputs and a local integration
test. Run `python3 -m unittest discover -s tests -v` for that integration test,
and the system skill validator with the repository's shared validation Python.

Keep future changes under their existing owners:

- **Instructions:** edit `SKILL.md` and the relevant reference after a real task
  demonstrates a routing or application problem. Keep project colors, fonts,
  components, and product requirements in that project's design system.
- **Execution and installation:** edit `scripts/` and `install-local.sh`.
  `common/` remains the canonical runtime owner; preserve the complete required
  helper set in the installer and verify execution of the installed copy.
- **Upstream updates:** review the selected core at a new pinned revision,
  replace approved runtime/catalog inputs, and update their manifest hashes and
  source commit together. Preserve attribution and recheck all affected modes.
- **Necessary local fixes:** prefer an adapter or an approved upstream fix.
  Patch `runtime/` only for an established defect that those options cannot
  resolve. Document the reason and changed behavior in `SECURITY_REVIEW.md`, set
  `local_runtime_modifications` to `true`, and update affected manifest hashes
  after review. Add the defect regression and run the applicable checks.

Treat `runtime/` as an unchanged third-party library during ordinary work.
After any accepted source change, rerun the canonical installer and compare the
installed files with source. Keep local config untracked. No plugin, updater,
dependency downloader, or separate fork-maintenance mechanism is required.
