# Current source artifact install evidence — 2026-12-23

Environment: Linux x86-64, Python 3.12, Node 22. The Python test virtual
environment used system site packages containing cryptography 41.0.7. The
npm offline test used a previously populated npm cache. No registry request
was needed for the installation commands below.

Build command:

```sh
/tmp/googly23-release-venv/bin/python scripts/build_release.py
```

Result: source tests passed and local wheel, sdist, npm tarball and SHA-256
checksums were written to ignored `artifacts/release/0.1.0-alpha.2/`.
The wheel and sdist include Python SDK source, `py.typed`, CLI entry point and
Apache-2.0 license. The npm tarball includes built ESM JavaScript,
declarations, CLI, README, license and package metadata. Listing these
artifacts found no `.env` file.

Install checks:

```sh
python3 -m venv --system-site-packages /tmp/<fresh>/venv
/tmp/<fresh>/venv/bin/pip install --no-index --no-deps artifacts/release/0.1.0-alpha.2/googly_23-0.1.0a1-py3-none-any.whl
/tmp/<fresh>/venv/bin/python -c 'from googly_23 import Mesh; print(Mesh.__name__)'
/tmp/<fresh>/venv/bin/googly-23 --help
cd /tmp/<fresh>/node
npm install --offline /home/siddharth-b-n/Downloads/Side-Hustle/googly-23/artifacts/release/0.1.0-alpha.2/googly-23-0.1.0-alpha.2.tgz
node --input-type=module -e 'import {Mesh} from "googly-23"; console.log(Mesh.name)'
node node_modules/googly-23/dist/cli.js --help
```

Result: both imports printed `Mesh`; both CLIs displayed help. npm installed
20 packages from its cache. Artifact SHA-256 values are in the ignored
`artifacts/release/0.1.0-alpha.2/SHA256SUMS` file. The Python wheel hash was
`3133f548efb5e03bf3825d313b90165fca1740dc945b3079d8086c4b52e6b3dc`;
the npm tarball hash was
`ae08864814402ffbba270b780f58e697922b9b853e6fb2b5594f77beb10e64c9`.

These checks do not prove a dependency-closed offline bundle or sdist install.
Current public registry alphas are older than these source artifacts. No
publication occurred.
