# Third-party audit: bgutil-ytdlp-pot-provider

Reviewed artifact:

- Repo: `Brainicism/bgutil-ytdlp-pot-provider`
- Tag: `2.0.2`
- Commit: `26475e9d3665b972c4aeb83b4dbaafcf64b88438`
- Dependency review: `2027-01-02`
- Exact archive identities: `config/vendor-manifest.toml`

## What was reviewed

- `plugin/pyproject.toml`
- `plugin/yt_dlp_plugins/extractor/getpot_bgutil.py`
- `plugin/yt_dlp_plugins/extractor/getpot_bgutil_http.py`
- `plugin/yt_dlp_plugins/extractor/getpot_bgutil_script.py`
- `server/package.json`
- `server/package-lock.json`
- `server/deno.lock`
- `server/deno.json`
- `server/scripts/check_lockfiles.ts`
- `server/src/generate_once.ts`
- `server/src/main.ts`
- `server/src/session_manager.ts`
- `server/src/utils.ts`

## Findings

1. The Python yt-dlp plugin is lightweight and declares no Python package dependencies.
2. The server/script side has a much larger Node dependency surface, including `bgutils-js`, `youtubei.js`, `jsdom`, `axios`, `express`, `proxy-agent`, and `canvas`.
3. `npm audit` reported zero vulnerabilities in the reviewed dependency tree. The provider passes URLs directly to Axios. The production install excludes `minimatch` and other development dependencies.
4. Both lockfiles describe the same package versions and integrity hashes, verified by upstream's `server/scripts/check_lockfiles.ts`. The package and npm lock root both identify the reviewed release.
5. The common proxy setter permits HTTP, HTTPS and SOCKS only. PAC, FTP, file and data schemes fail before the provider creates its fetch client. This applies to explicit script arguments, HTTP request bodies and `HTTPS_PROXY`, `HTTP_PROXY` and `ALL_PROXY` fallbacks.
6. HTTP mode now binds to localhost, requires JSON and rejects browser-originated requests. It remains unauthenticated and is not the chosen steady-state mode. The upstream security fixes are described in [release 2.0.0](https://github.com/Brainicism/bgutil-ytdlp-pot-provider/releases/tag/2.0.0).
7. The provider executes challenge-related JavaScript fetched from YouTube. This is expected for token generation and remains the dominant residual risk.
8. The archived runtime contains production dependencies only. Only the reviewed `canvas` lifecycle script ran while building that runtime; the development toolchain and `@swc/core` are excluded.

## Local modifications

The Python plugin and provider TypeScript sources match the pinned upstream commit.
The provider archive has these explicit local changes:

- `package.json`: replace upstream's `basic-ftp` override with `6.2.6`. Upstream's `6.2.1` is affected by later advisories, including [GHSA-5pm8-86m8-9m6r](https://github.com/patrickjuchli/basic-ftp/security/advisories/GHSA-5pm8-86m8-9m6r).
- The npm and Deno lockfiles pin compatible security updates for runtime and development dependencies. The dependency graph excludes `ws`.
- `deno.json`: use `nodeModulesDir = "manual"` and a frozen lock. Normal execution consumes the packaged tree rather than materializing dependencies or changing the lock. Preserve upstream's lifecycle-script allowlist; runtime execution does not invoke installation.

## Rebuilding the reviewed runtime

Use the pinned upstream commit, then overlay `package.json`, `package-lock.json`,
`deno.lock` and `deno.json` from `third_party/bgutil-provider/` into `server/`.
Prepare a clean staging directory, not an installed skill. Build with:

```bash
cd server
npm ci --omit=dev --ignore-scripts --no-audit --no-fund
npm rebuild canvas --foreground-scripts
node scripts/check_lockfiles.ts
```

Only `canvas` may run its install script. Review any newly introduced lifecycle
scripts before another rebuild. The resulting tree runs under Deno; Node is a
build prerequisite, not an additional runtime requirement for script mode.
The plugin requires Deno 2.4.3 or newer, despite the upstream README's broader
minimum.

The reviewed macOS ARM64 archive was assembled with Node 26.14.0 and npm
11.21.3 and verified with Deno 2.9.8. After confirming that the package sources
matched, we reused the audited `canvas` 3.2.3 binary built with Node 26.12.1
and npm 11.20.0. No lifecycle scripts ran during assembly. For a clean build
or a different platform, rebuild and verify `canvas` as described above.

Package the complete `server/` tree, including `node_modules`, and the unchanged
plugin subtree as separate gzip tar archives. Preserve relative symlinks, reject
external links, exclude Python bytecode and macOS sidecars, and normalize tar
ownership and timestamps. Update archive hashes and provenance together.
Ordinary installation must use these local reviewed archives without network.

## Verification

- Regression tests extract the current archive, compare its metadata with the repository owners, and run with an empty Deno cache.
- A native canvas import and upstream lockfile comparison verify the packaged runtime.
- Shared-boundary tests exercise unsafe protocols and HTTP/HTTPS/SOCKS controls. CLI tests deny all network access; HTTP tests permit loopback only and require a 400 response for rejected proxies.
- Live verification must establish an actual fresh nonempty token, not only plugin registration. Use public video subtitles without browser cookies or media downloads.
- bgutil 1.3.1 is retired. Its downgrade archives and staging runtime copies were removed after verification of 2.0.2. Ordinary installation uses only the reviewed inputs in `config/vendor-manifest.toml`.

## Chosen mitigations

- Use `provider-script` without a persistent listener
- Use a dedicated vendor directory under the installed skill
- Materialize the reviewed provider assets from audited local archives via `config/vendor-manifest.toml` instead of fetching them during ordinary install
- Keep the canonical audit companion files for the provider path in `third_party/bgutil-provider/` and `third_party/bgutil-plugin/`
- Keep the vendored installed copy byte-for-byte aligned with the reviewed archive payload; integration changes belong only to the surrounding skill code and install/bootstrap layer
- Keep yt-dlp plugins disabled outside explicit provider modes
- Prefer Deno script mode so no TypeScript build toolchain is needed
- Install only runtime dependencies for the provider path
- Keep browser cookies out of the steady-state path

## Residual risk

The provider still executes challenge-related JavaScript obtained from YouTube. This is inherent to the current PO token mechanism and cannot be eliminated without abandoning this provider class entirely.
