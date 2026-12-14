# OPI 3.0.0: third-party components and licences

Software bill of materials for OPI 3.0.0 (`main`, commit `4232d06`), generated 2026-12-14 from `uv.lock`.

- OPI itself is developed by Baltic RCC and licensed under MPL-2.0 (`LICENSE`). The repository contains no third-party source code; parts of the configuration code come from Baltic RCC's own EMF project (MPL-2.0).
- At run time OPI installs 46 third-party open-source packages from PyPI and 2 packages developed in-house by Baltic RCC (brcc-apis, brcc-n1-analysis). None of them is stored in or distributed with this repository.
- Full licence and notice texts: `THIRD_PARTY_LICENSES.txt`. Machine-readable SBOM (CycloneDX 1.6): `sbom.cdx.json`.

## Licence summary

| Licence | Packages |
|---|---|
| MIT | 22 |
| BSD-3-Clause | 11 |
| Apache-2.0 | 7 |
| MPL-2.0 | 2 |
| Apache-2.0 AND BSD-3-Clause | 1 |
| BSD-2-Clause AND Unlicense AND MIT | 1 |
| MIT-0 | 1 |
| PSF-2.0 | 1 |

## Packages

Installed for CPython 3.11, Linux x86_64. Direct = listed in `pyproject.toml`.

| Package | Version | Licence | Direct | Required by |
|---|---|---|---|---|
| [aniso8601](https://pypi.org/project/aniso8601/10.0.1/) | 10.0.1 | BSD-3-Clause* |  | opdm-api, triplets |
| [annotated-types](https://pypi.org/project/annotated-types/0.8.0/) | 0.8.0 | MIT |  | pydantic |
| [argon2-cffi](https://pypi.org/project/argon2-cffi/25.1.0/) | 25.1.0 | MIT |  | minio |
| [argon2-cffi-bindings](https://pypi.org/project/argon2-cffi-bindings/26.1.0/) | 26.1.0 | MIT |  | argon2-cffi |
| [attrs](https://pypi.org/project/attrs/26.1.0/) | 26.1.0 | MIT |  | zeep |
| [certifi](https://pypi.org/project/certifi/2026.10.23/) | 2026.10.23 | MPL-2.0 |  | elastic-transport, minio, requests |
| [cffi](https://pypi.org/project/cffi/2.1.1/) | 2.1.1 | MIT-0 |  | argon2-cffi-bindings |
| [charset-normalizer](https://pypi.org/project/charset-normalizer/3.5.2/) | 3.5.2 | MIT |  | requests |
| [edx](https://pypi.org/project/edx/0.0.17/) | 0.0.17 | MIT |  | brcc-apis |
| [elastic-transport](https://pypi.org/project/elastic-transport/8.19.0/) | 8.19.0 | Apache-2.0* |  | elasticsearch |
| [elasticsearch](https://pypi.org/project/elasticsearch/8.11.0/) | 8.11.0 | Apache-2.0 | yes | brcc-apis, opi |
| [et-xmlfile](https://pypi.org/project/et-xmlfile/2.0.0/) | 2.0.0 | MIT |  | openpyxl |
| [idna](https://pypi.org/project/idna/3.20/) | 3.20 | BSD-3-Clause |  | requests |
| [isodate](https://pypi.org/project/isodate/0.7.2/) | 0.7.2 | BSD-3-Clause* | yes | opi, zeep |
| [lxml](https://pypi.org/project/lxml/6.1.3/) | 6.1.3 | BSD-3-Clause |  | brcc-apis, edx, opdm-api, triplets, zeep |
| [minio](https://pypi.org/project/minio/7.2.20/) | 7.2.20 | Apache-2.0 |  | brcc-apis |
| [networkx](https://pypi.org/project/networkx/3.6.1/) | 3.6.1 | BSD-3-Clause |  | pypowsybl |
| [numpy](https://pypi.org/project/numpy/2.0.0/) | 2.0.0 | BSD-3-Clause* | yes | opi, pandas |
| [opdm-api](https://pypi.org/project/opdm-api/0.1.3/) | 0.1.3 | MIT |  | brcc-apis |
| [openpyxl](https://pypi.org/project/openpyxl/3.1.5/) | 3.1.5 | MIT | yes | opi |
| [pandas](https://pypi.org/project/pandas/2.2.3/) | 2.2.3 | BSD-3-Clause* | yes | brcc-apis, brcc-n1-analysis, opi, pypowsybl, triplets |
| [pika](https://pypi.org/project/pika/1.4.4/) | 1.4.4 | BSD-3-Clause |  | brcc-apis |
| [platformdirs](https://pypi.org/project/platformdirs/4.14.0/) | 4.14.0 | MIT |  | zeep |
| [prettytable](https://pypi.org/project/prettytable/3.18.0/) | 3.18.0 | BSD-3-Clause |  | pypowsybl |
| [pycparser](https://pypi.org/project/pycparser/3.12/) | 3.12 | BSD-3-Clause |  | cffi |
| [pycryptodome](https://pypi.org/project/pycryptodome/4.2.0/) | 4.2.0 | BSD-2-Clause AND Unlicense AND MIT |  | minio |
| [pydantic](https://pypi.org/project/pydantic/2.14.1/) | 2.14.1 | MIT | yes | brcc-n1-analysis, opi, pydantic-settings |
| [pydantic-core](https://pypi.org/project/pydantic-core/2.50.1/) | 2.50.1 | MIT |  | pydantic |
| [pydantic-settings](https://pypi.org/project/pydantic-settings/2.16.2/) | 2.16.2 | MIT |  | brcc-n1-analysis |
| [pypowsybl](https://pypi.org/project/pypowsybl/1.16.1/) | 1.16.1 | MPL-2.0 | yes | brcc-apis, brcc-n1-analysis, opi |
| [python-dateutil](https://pypi.org/project/python-dateutil/3.0.0/) | 3.0.0 | Apache-2.0 AND BSD-3-Clause* |  | pandas |
| [python-dotenv](https://pypi.org/project/python-dotenv/1.2.4/) | 1.2.4 | BSD-3-Clause |  | pydantic-settings |
| [pytz](https://pypi.org/project/pytz/2026.6/) | 2026.6 | MIT |  | pandas |
| [requests](https://pypi.org/project/requests/2.34.2/) | 2.34.2 | Apache-2.0 |  | brcc-apis, edx, opdm-api, requests-file, requests-toolbelt, zeep |
| [requests-file](https://pypi.org/project/requests-file/3.0.1/) | 3.0.1 | Apache-2.0* |  | zeep |
| [requests-toolbelt](https://pypi.org/project/requests-toolbelt/1.0.0/) | 1.0.0 | Apache-2.0* |  | zeep |
| [six](https://pypi.org/project/six/1.17.0/) | 1.17.0 | MIT |  | python-dateutil |
| [triplets](https://pypi.org/project/triplets/0.0.17/) | 0.0.17 | MIT |  | brcc-n1-analysis |
| [typing-extensions](https://pypi.org/project/typing-extensions/4.16.0/) | 4.16.0 | PSF-2.0 |  | minio, pydantic, pydantic-core, pydantic-settings, typing-inspection |
| [typing-inspection](https://pypi.org/project/typing-inspection/0.4.4/) | 0.4.4 | MIT |  | pydantic, pydantic-settings |
| [tzdata](https://pypi.org/project/tzdata/2026.6/) | 2026.6 | Apache-2.0 |  | pandas, python-dateutil |
| [urllib3](https://pypi.org/project/urllib3/2.8.0/) | 2.8.0 | MIT |  | edx, elastic-transport, minio, opdm-api, requests |
| [wcwidth](https://pypi.org/project/wcwidth/0.9.4/) | 0.9.4 | MIT* |  | prettytable |
| [word2number](https://pypi.org/project/word2number/1.1/) | 1.1 | MIT* |  | brcc-n1-analysis |
| [xmltodict](https://pypi.org/project/xmltodict/1.0.4/) | 1.0.4 | MIT |  | opdm-api |
| [zeep](https://pypi.org/project/zeep/4.3.3/) | 4.3.3 | MIT |  | edx, opdm-api |
| brcc-apis | 1.6.0 | Baltic RCC in-house, not published | yes | opi |
| brcc-n1-analysis | 0.0.3 | Baltic RCC in-house, not published | yes | opi |

## Notes

- Licences are as declared in each package's metadata. \* = the package declares only a generic classifier or the full text, so the SPDX identifier was taken from its licence file.
- numpy: The binary wheel also bundles OpenBLAS (BSD-3-Clause), LAPACK and the GCC runtime library (GPL-3.0-or-later with the GCC Runtime Library Exception); all are listed in its LICENSE.txt.
- pypowsybl: The binary wheel bundles native libraries (PowSyBl Java code compiled with GraalVM native-image, OR-Tools with SCIP, SuiteSparse KLU, SUNDIALS) whose licences are not listed in the package metadata.
- triplets: The package ships no licence file; its metadata declares MIT.
- On Python 3.12+ networkx 3.7 replaces 3.6.1 (BSD-3-Clause).
- brcc-apis and brcc-n1-analysis are developed in-house by Baltic RCC and installed from its internal package index; they are not published and not distributed with OPI.
- All PyPI packages were checked against `uv.lock`: every locked file hash matches the file published on PyPI.
