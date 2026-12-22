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
