# OSS packaging and publication
No external service required at runtime or to build/test from cached dependencies. Proposed Apache-2.0 license for original code; include LICENSE, NOTICE, third-party notices, SBOM (SPDX/CycloneDX locally generated), compatible OSS dependency review (license, maintenance, vulnerabilities, transitive size, platform, offline usability). Lock dev dependencies; runtime ranges justified. Security policy with private maintainer-configured disclosure, contribution guidelines, code of conduct, governance, support, changelog, semver/deprecation and protocol compatibility. Verify current upstream docs/registry policies and names before publish. Names "googly-23" on PyPI/npm unverified; if unavailable propose owner-approved consistent alternative, npm scope public if desired; never impersonate existing project. No public registration, git push/tag/release or publication without explicit owner authorization.

## Build and validation (target commands; execute after real package scaffolding)
Python: from packages/python clean environment, python -m build; python -m twine check dist/*; inspect wheel/sdist contents, create venv and pip install --no-index --find-links <wheelhouse> dist/<wheel>; test sdist with cached build deps, import and CLI; optional extras validated separately. No secrets in metadata; README, license, project URLs, supported versions, typed marker, CLI.
Node: from packages/typescript npm ci (or offline with prepared cache), npm run build, npm test, npm pack --dry-run, npm pack; inspect tarball, package exports/types/bin/engines/license, clean JS/TS consumer install tarball with offline prepared cache or bundled dependencies as appropriate; npm install --offline explicitly after cache populated. No dev deps mandatory runtime. Avoid postinstall network calls. CLI bin conflict documented.
Offline bundle: OS/arch/runtime-specific wheelhouse with transitive/build deps, npm cache/tarballs with integrity and lockfile, source/README, checksums, licenses. Verify offline install on clean reduced-network environment, no registry fallback. Public registries distribution only, never runtime. No promised registry free forever; mirror or direct artifact available.
## Release process
1. Review ACCEPTANCE gates per module, actual results, threats, limitations, package name and ownership. Version consistent Python/Node for common core; optional independent versions advertise extension compatibility. Protocol version separate, breaking wire changes require negotiation/new major and compatibility tests.
2. Generate versioned artifacts, checksums, SBOM, changelog, provenance if available; reproduce where practical, record hashes. Scan for secrets/unexpected files.
3. Obtain owner's explicit approval for exact registry/account/name/version/artifacts; interactive auth/trusted publishing per current registry requirements; tokens never in code/log/config. Do not attempt to claim names automatically.
4. Approved commands only: python -m twine upload dist/*; npm publish --access public (actual project paths/registry verified). Verify public package install independently when network allowed; compare artifact hashes and version, record URL. If partial publish, do not blindly retry or overwrite; inspect registry state, inform owner and plan coordinated patch.
5. Authorized git tag/release only after verification; publish release notes, docs, maintain semver. If no credentials/approval/network mark PREPARED not PUBLISHED.

## Current prerelease

The published development versions are Python `0.1.0a1` and npm `0.1.0-alpha.2`.
P1 remains incomplete. Review STATUS and LIMITATIONS before any public
prerelease. Stable release gates have not passed.

Run `python3 scripts/build_release.py` with setuptools 77+, wheel, cryptography,
Node and TypeScript dependencies installed. This runs local tests and writes
artifacts and SHA-256 checksums under `artifacts/release/`. It never publishes
or reads credentials.

The local ignored `.env` may contain `NPM_ACCESS` and `PyPI_ACCESS` for an
authorized release. Keep it private and never commit or print it. Use a
short-lived, least-privilege token where supported. npm requires a granular
publish token with the appropriate 2FA setting for noninteractive publishing.
PyPI tokens use the `__token__` username. Check registry ownership and current
policies before uploading.

The verified public install commands are
`python -m pip install googly-23` and `npm install googly-23`. Stable default
install commands require a stable release. Other languages can implement the
documented wire protocol; native SDKs currently cover Python and Node.

## Release verification

PyPI 0.1.0a1 is publicly available as a wheel and normalized source archive. A fresh virtual environment installed it using `pip install googly-23`. The source archive required a modern setuptools backend for its normalized name.

npm 0.1.0-alpha.2 was approved through staged publishing with the latest tag. The initial alpha.1 is also visible with the alpha tag. A fresh npm project installed the latest tag and imported Mesh successfully.
