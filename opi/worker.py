import sys
import json
import logging
import contextvars
import config
from opi.timeframes import get_opi_timestamps, get_input_dir, get_uap_offset_time, get_opi_year
from opi.timeframes import get_run_time, get_uap_time
from opi.integrations import set_task_version
from opi.outages import set_outage_corrections
from opi.common import parse_app_properties
from opi.assessment import OpiTask, RunInputs, OutagePlanIncompatibilityAssessment, get_loadflow_settings_keys
from opi.report import get_report_tables, save_report_to_dir
from opi.common import setup_logging, add_elk_handler
from opi.region import MERGE_TYPE, ASSESSED_AREAS, EXTERNAL_AREAS
import pypowsybl as pp

logger = logging.getLogger(__name__)


def main() -> None:
    setup_logging()
    parse_app_properties(caller_globals=globals(), path=config.paths.integrations.elastic)
    add_elk_handler(elk_server=ELK_SERVER, elk_api_key=ELK_API_KEY, index='opi-logs')
    # Parsed after the ELK handler is added, so the run config echo reaches opi-logs
    parse_app_properties(caller_globals=globals(), path=config.paths.opi.worker)

    # Uncaught errors, e.g. in the run preparation below, are logged (also to opi-logs); exit code stays 1
    sys.excepthook = lambda *exc_info: logger.critical("OPI run failed", exc_info=exc_info)
    logger.info(f"pypowsybl {pp.__version__}")
    # region.properties is parsed at import, before logging is set up
    logger.info(f"OPI region: {MERGE_TYPE} models, assessed areas {ASSESSED_AREAS}, external areas {EXTERNAL_AREAS}")
    if json.loads(SEND_TO_ELK.lower()) and not ELK_SERVER:
        logger.error("SEND_TO_ELK is on but ELK_SERVER is empty, exiting worker")
        sys.exit(1)

    # One run time for the timestamps, the UAP query and the Y-1 year; RUN_TIME set for a rerun of old data
    run_time = get_run_time(RUN_TIME, RUN_TIME_OFFSET)
    logger.info(f"OPI run time: {run_time:%Y-%m-%d %H:%M}" + (f" (RUN_TIME {RUN_TIME})" if RUN_TIME.strip() else ""))
    uap_offset_time = get_uap_offset_time(time_offset=UAP_SEARCH_WINDOW, time_horizon=TIME_HORIZON)
    timestamps = get_opi_timestamps(run_time=run_time, timestamps_per_day=CALCULATION_TIMES.split(","),
                                    time_horizon=TIME_HORIZON, set_timestamps=SET_CALCULATION_DATES,
                                    uap_query_offset=uap_offset_time)
    if not timestamps:
        logger.error(f"No OPI timestamps generated (TIME_HORIZON={TIME_HORIZON}, "
                     f"SET_CALCULATION_DATES={SET_CALCULATION_DATES!r}), exiting worker")
        sys.exit(1)

    opi_year = get_opi_year(timestamps)
    task_version = set_task_version(timestamps=timestamps, time_horizon=TIME_HORIZON, set_version=RESULT_VERSION)
    outage_corrections = set_outage_corrections(FORCE_IN_SERVICE, FORCE_OUTAGE)

    tasks = [OpiTask(time_horizon=TIME_HORIZON,
                     scenario_timestamp=timestamp.isoformat(),
                     opi_year=opi_year,
                     task_version=task_version,
                     model_version=MODEL_VERSION,
                     model_dir=MODEL_DIR,
                     validate_models=json.loads(VALIDATE_MODELS.lower()),
                     send_to_elk=json.loads(SEND_TO_ELK.lower()),
                     output_dir=OUTPUT_DIR,
                     import_minio_models=json.loads(USE_MINIO_YR_MODELS.lower()),
                     reconnect_outages=json.loads(RECONNECT_NON_UAP_OUTAGES.lower()),
                     export_models=json.loads(EXPORT_MODELS_TO_MINIO.lower()),
                     inertia_enabled=json.loads(CALCULATE_INERTIA.lower()),
                     sar_to_rmq=json.loads(SAR_TO_RMQ.lower()),
                     sar_to_storage=json.loads(SAR_PROFILE_TO_STORAGE.lower()),
                     sar_voltage_violations=json.loads(SAR_INCLUDE_VOLTAGE_VIOLATIONS.lower()),
                     sar_loading_limit=float(SAR_LOADING_LIMIT),
                     outage_corrections=outage_corrections)
             for timestamp in timestamps]

    logger.info(f"OPI run: {TIME_HORIZON}, version {task_version}, {len(tasks)} timestamp(s): "
                f"{[task.scenario_timestamp for task in tasks]}")
    uap_time = get_uap_time(run_time, TIME_HORIZON, timestamps)
    if uap_time < run_time:
        logger.info(f"Assessed period started before the run time: UAP batch as of {uap_time:%Y-%m-%d %H:%M} "
                    f"(rerun of old data)")
    # LF settings, input lists and the UAP batch are the same for every timestamp of the run
    lf_settings_keys = get_loadflow_settings_keys(SET_LF_SETTINGS, LF_SETTINGS_PRIORITY,
                                                  dynamic=json.loads(ENABLE_DYNAMIC_LF_SETTINGS.lower()))
    inputs = RunInputs.load(time_horizon=TIME_HORIZON, lf_settings_keys=lf_settings_keys,
                            use_local_inputs=json.loads(USE_LOCAL_INPUT_LISTS.lower()),
                            data_import_folder=get_input_dir(time_horizon=TIME_HORIZON),
                            uap_time=uap_time, uap_query_offset=uap_offset_time,
                            inertia_enabled=json.loads(CALCULATE_INERTIA.lower()), input_dir=INPUT_DIR)
    failed = []
    report_tables = []
    for number, task in enumerate(tasks, start=1):
        logger.info(f"OPI task {number}/{len(tasks)} starting: {TIME_HORIZON} {task.scenario_timestamp} v{task_version}")
        # Own context per task: its log metadata does not leak into the next task or the run summary
        task_context = contextvars.copy_context()
        assessment = OutagePlanIncompatibilityAssessment(task, inputs)
        try:
            task_context.run(assessment.run)
        except Exception as e:
            task_context.run(logger.exception, f"OPI task {number}/{len(tasks)} failed: {task.scenario_timestamp}: {e}")
            failed.append(task.scenario_timestamp)
        if OUTPUT_DIR and assessment.opi_results:
            report_tables.append(get_report_tables(assessment.opi_results))

    if OUTPUT_DIR:
        save_report_to_dir(report_tables, TIME_HORIZON, OUTPUT_DIR)

    logger.info(f"OPI run finished: {len(tasks) - len(failed)}/{len(tasks)} timestamp(s) succeeded"
                + (f", failed: {failed}" if failed else ""))
    # Job fails only when no timestamp succeeded
    sys.exit(1 if len(failed) == len(tasks) else 0)


if __name__ == "__main__":
    main()
