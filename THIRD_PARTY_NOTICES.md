# Third-party notices and provenance

Replay Jam's own source is MIT licensed. Its dependencies and fonts keep their original licenses. This inventory was checked on 6 December 2026 against the installed Python environment, the three JavaScript lockfiles and the unmodified notice files shipped by those packages.

The exact package versions, declared licenses, source links and SHA-256 hashes of copied notices are in [docs/dependency-licenses.json](docs/dependency-licenses.json). Full texts are preserved in [third_party/licenses](third_party/licenses). Browser distributions include [web/public/third-party-notices.txt](web/public/third-party-notices.txt); the recorder has its own [THIRD_PARTY_NOTICES.txt](packages/recorder/THIRD_PARTY_NOTICES.txt).

## Runtime components

| Component | Checked version | License |
| --- | --- | --- |
| rrweb, rrweb-snapshot, rrdom, @rrweb/record, @rrweb/replay, @rrweb/types, @rrweb/utils | 2.3.1 | MIT |
| Playwright Core | 1.65.2 | Apache-2.0 |
| ipaddr.js | 2.2.0 | MIT |
| React and React DOM | 19.2.0 | MIT |
| Lucide React | 0.468.0 | ISC, with Feather portions under MIT |
| PydanticAI Slim and Pydantic Graph | 2.79.0 | MIT |
| Pydantic | 2.14.4 | MIT |
| Pydantic Core | 2.50.5 | MIT |
| FastAPI | 0.165.2 | MIT |
| SQLModel | 0.0.50 | MIT |
| SQLAlchemy | 2.1.10 | MIT |
| AnyIO | 4.16.0 | MIT |
| Uvicorn | 0.55.0 | BSD-3-Clause |
| Logfire | 6.2.0 | MIT |
| Google Gen AI | 2.34.0 | Apache-2.0 |
| certifi | 2026.11.20 | MPL-2.0 |

The complete transitive inventory is in the JSON report. It also includes build dependencies so that their notices remain available. Package metadata is not a license change or a blanket clearance of every possible future distribution.

The rrweb 2.3.1 NPM packages declare MIT but omit a standalone license file. Their unchanged license was copied from release commit [33ad9604e14a62426e04ac597e749fc7d7039935](https://github.com/rrweb-io/rrweb/blob/33ad9604e14a62426e04ac597e749fc7d7039935/LICENSE): Copyright (c) 2018 Contributors. Its source and content hash are recorded in [third_party/upstream/provenance.json](third_party/upstream/provenance.json).

Lucide's notice identifies Lucide Contributors 2022 and the portions held by Cole Bemis 2013-2022 as part of Feather. Both the supplied ISC notice and the original [Feather MIT license](https://github.com/feathericons/feather/blob/1b002399e8758fb2bccea4d07312dc9e0f43dcb8/LICENSE) are included.

certifi's MPL-2.0 license is preserved with its package. The project does not modify certifi's files. The corresponding upstream release and source archive are available from [certifi 2026.11.20 on PyPI](https://pypi.org/project/certifi/2026.11.20/#files).

## Fonts

The website distributes unmodified WOFF/WOFF2 files from these packages. Their full copyright statements and SIL Open Font License 1.1 texts are included in the browser notices and copied notice directory.

| Font package | Version | Attribution | License |
| --- | --- | --- | --- |
| @fontsource/dm-sans | 5.2.8 | Copyright 2014 The DM Sans Project Authors, [DM Fonts](https://github.com/googlefonts/dm-fonts) | OFL-1.1 |
| @fontsource/instrument-serif | 5.2.8 | Copyright 2022 The Instrument Serif Project Authors, [Instrument Serif](https://github.com/Instrument/instrument-serif) | OFL-1.1 |

The fonts retain OFL-1.1; Replay Jam's MIT license does not relicense them.

## Build tooling and data

Vite 7.3.8 and esbuild 0.28.2 declare MIT. TypeScript declares Apache-2.0. The dependency inventory records separate tool versions where the recorder and dashboard differ.

[caniuse-lite](https://github.com/browserslist/caniuse-lite) 1.0.30001830 declares CC-BY-4.0. It is an unmodified build dependency, attributed to the caniuse-lite contributors and [Can I Use](https://caniuse.com/) data contributors. Its license is copied under `third_party/licenses/javascript/caniuse-lite_1.0.30001830/`. It is not application code under Replay Jam's MIT license.

## Optional PostgreSQL driver

The optional `postgres` extra resolves to psycopg and psycopg-binary 3.3.9, each declaring **LGPL-3.0-only**. They are not installed or redistributed in the default SQLite Docker image. The audit inspected the pure Python wheel and the CPython 3.14 Linux x86_64 binary wheel from the URLs and hashes pinned in `uv.lock`, without executing them. Their supplied licenses are preserved here.

Operators distributing a custom image with this extra must retain the driver's applicable notices and source/replacement provisions. The binary wheel also bundles native libraries, but its wheel contains only the Psycopg LGPL notice. This audit does not claim that a custom binary distribution's native-library attribution is complete. Source and installation guidance: [Psycopg](https://github.com/psycopg/psycopg), [psycopg 3.3.9 files](https://pypi.org/project/psycopg/3.3.9/#files), [psycopg-binary 3.3.9 files](https://pypi.org/project/psycopg-binary/3.3.9/#files).

## Browser and container distribution

Chromium includes many third-party components with their own notices. The Docker build keeps the browser distribution and its `LICENSE.headless_shell`/embedded credits under `/ms-playwright`, and keeps Debian package notices under `/usr/share/doc`. Those platform-specific files remain authoritative for the browser and OS installed by that build; the Python/JavaScript inventory does not replace them.

The container seccomp profile derives from Moby/profiles commit `9ee3204f0d0cfa19ca2c6a7b0fcf5a2b353954ae`, under Apache-2.0. Replay Jam adds an allow group for `clone`, `setns` and `unshare` so Chromium can create its sandbox, following Playwright's recommendation. The original license and exact modification are preserved in [docker/MOBY-LICENSE](docker/MOBY-LICENSE) and [docker/README.md](docker/README.md).

## First-party code and synthetic fixtures

The replay timeline, signal processing and visual verification originated in POPJAM's first-party internal replay tooling and were adapted for this standalone release. No customer recording, private configuration or POPJAM Git history is included. The demo sessions are synthetic test journeys; [fixtures/provenance.json](fixtures/provenance.json) records their origin. Saved demo findings are labeled as illustrative examples, not freshly generated model results.

## Reproduce the inventory

After `uv sync` and `npm ci` in `web`, `packages/recorder` and `renderer`, run:

```sh
uv run python scripts/audit-licenses.py
```

To inspect optional wheels without installing them, supply `--optional-wheels <directory>` after downloading the exact artifacts in `uv.lock` and checking their recorded SHA-256 hashes. CI runs the same inventory against its installed environment and preserves the report as a verification artifact. A dependency upgrade requires regenerating the inventory and the distributed notice files.
