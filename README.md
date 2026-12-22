## Overview

This project implements the **Outage Planning Incompatibility (OPI)** assessment on **CGMES merged grid models**, a core regional service within the **Outage Planning Coordination (OPC)** process defined by **ENTSO-E** and monitored by **ACER** under the EU System Operation Guideline (SO GL - Regulation 2017/1485) and Electricity Regulation (EU 2019/943).
For each scenario timestamp it applies the TSOs' planned outages to the regional CGMES merged model, runs an N-1 security analysis with pypowsybl and reports the overloads that point to potential OPIs.

### Context & Regulation

In the European electricity grid, Transmission System Operators (TSOs) and Regional Coordination Centres (RCCs) must coordinate planned outages of cross-border grid assets, power plants, and major network elements to maintain operational security and grid stability.

* **OPC (Outage Planning Coordination):** The pan-European operational framework established to collect, merge, and evaluate asset outage schedules across multiple timeframes (Year-Ahead to Week-Ahead).
* **OPI (Outage Planning Incompatibility):** A situation where planned outages put operational security at risk.

### How it works

* **Timestamps:** Selected per time horizon: Year-Ahead, Month-Ahead or Week-Ahead. For Year-Ahead only the critical timestamps of each season are assessed.
* **Models:** The CGMES merged model of each timestamp is taken from the merging process.
* **Outages:** The TSOs' planned outages are matched to the model elements and applied to the model.
* **Validation:** The model must solve before and after the outages are applied.
* **N-1 analysis:** Agreed contingencies are simulated and the assessed elements are checked for overloads. Neighbouring areas outside the assessed region are kept only for realistic flows.
* **Results:** Flows, system balance, confirmed outages and overloads are stored in Elasticsearch. The model with outages applied can be exported.
* **Report:** A report per time horizon lists the overloads above the agreed thresholds.

## Install and run

OPI is meant to run on the full integration stack: merged models from MinIO (found through Elasticsearch), UAP outages from Elasticsearch, results and logs to Elasticsearch, OPI models and reports to MinIO, SAR profiles to RabbitMQ. For checks and analysis it can also run offline from local files, without any of these; see [Local run](#local-run).

Python 3.11, dependencies pinned in `uv.lock`:

    uv sync

Run from the repository root. `python -m opi.worker` assesses the timestamps of `TIME_HORIZON` and sends the results to the `opi-*` indices in Elasticsearch; `python -m opi.report` builds the report Excel of a run and saves it to MinIO.

Configuration is in `config/`: `opi/worker.properties` (run), `opi/report.properties` (report), `opi/region.properties` (assessed region), `opi/lf_parameters.py` (load flow sets), `opi/yr.properties` (Y-1), `integrations/*.properties` (Elasticsearch, MinIO, RabbitMQ). An environment variable with a key's name overrides the key; credentials are set only that way. `inputs/<TH>/` holds header-only templates of the assessed element and contingency lists; the real lists come from MinIO (`USE_LOCAL_INPUT_LISTS = False`) or are put in `inputs/` when deployed.

### Timestamps

`TIME_HORIZON` sets the period assessed after the run time, which is now (or `RUN_TIME`) plus `RUN_TIME_OFFSET`:

| `TIME_HORIZON` | Period | Timestamps |
| --- | --- | --- |
| `WK` | next OPC week, Saturday to Friday | every day at `CALCULATION_TIMES` |
| `MO` | next calendar month | every day at `CALCULATION_TIMES` |
| `YR` | next year, or `YR_TARGET_YEAR` in `config/opi/yr.properties` | one per new set of active outages in the Y-1 UAP batch, at `CALCULATION_TIMES`; each uses the Y-1 model of its season (`YR_SEASONS`) |

- `CALCULATION_TIMES`: times of day in UTC, comma separated (default `09:30`).
- `SET_CALCULATION_DATES`: fixed days instead of the period, `YYYY_MM_DD` or `YYYY_MM_DD-YYYY_MM_DD`, comma separated.
- `RUN_TIME_OFFSET`: ISO 8601 duration added to the run time; `P1W` assesses the week after next.
- `RUN_TIME`: date and time of an earlier run, to rerun it; the UAP batch is then taken as of the period start.
- `UAP_SEARCH_WINDOW`: how old the UAP batch may be, ISO duration (default `-P2W` WK, `-P2M` MO, `-P6M` YR).
- `MODEL_VERSION`, `RESULT_VERSION`: `LATEST` or a number.

`opi.report` reads the same keys from `config/opi/report.properties`; set them as for the run you want reported.

### Local run

`LOCAL_RUN = True` (in `config/opi/worker.properties` or as an environment variable) runs offline from files, without Elasticsearch, MinIO, RabbitMQ or SAR; `ELK_SERVER`, `OBJECTSTORAGE_URL` and `RMQ_SERVER` must be empty. `<TH>` is the `TIME_HORIZON` (WK, MO or YR). Run `python -m opi.worker` from the repository root.

    inputs/<TH>/models/    model zips
    inputs/<TH>/uap/       one UAP xlsx
    inputs/<TH>/           assessed_element_list.xlsx, contingency_list.xlsx
    inputs/general/        inertia_ratings.xlsx (with CALCULATE_INERTIA = True)
    results/<TH>/          written by the run

- **Models:** one CGMES zip per timestamp, with the scenario time `yyyymmddThhmmZ` in the file name. The zip holds the profiles of all models and the boundary set, each zipped or as plain XML. The model needs a ControlArea for each assessed area (`ASSESSED_AREAS`). To export the OPI model, its SSH files must be named `…-<TSO>_SSH_…` or `…_<TSO>_SSH_…` (TSO names from `region.properties`), with an `…_SV_…` file next to them.
- **UAP:** one `.xlsx` exported from the OPC tool, header on row 4, columns `STATUS`, `CASE_ID`, `CASE-TYPE`, `ELEMENT-TYPE`, `LONG-NAME`, `ELEMENT-ID-EIC`, `ELEMENT-ID-MRID`, `DATE-FROM`, `TIME-FROM`, `DATE-TO`, `TIME-TO` (dates `dd.mm.yyyy`, times `HH:MM`). `CASE_ID` starts with the area code, or `TP_` and the area code. Only OUT and SSS rows are used; cancelled (`CAN`) and PROD rows are skipped.
- **Lists:** the columns of the tracked templates. The real lists replace those templates, so don't commit them; `models/`, `uap/` and `results/` are ignored by git.

Each model zip is one timestamp, at the time in its file name; put in one per timestamp you want assessed, for example seven for a whole OPC week. `RUN_TIME`, `RUN_TIME_OFFSET`, `CALCULATION_TIMES`, `SET_CALCULATION_DATES`, `UAP_SEARCH_WINDOW` and `MODEL_VERSION` are not used, and `RESULT_VERSION = LATEST` gives version 1. For `YR`, `YR_SEASONS` in `config/opi/yr.properties` must cover the model times; they are set for 2027 now.

Results: the OPI model zip of each timestamp, the report xlsx and the result tables of each timestamp as CSV.

For a model outside the Baltic region, change `config/opi/region.properties` and use the EU load flow sets (`SET_LF_SETTINGS = EU_DEFAULT`, `LF_SETTINGS_PRIORITY = EU_DEFAULT,EU_RELAXED`).
