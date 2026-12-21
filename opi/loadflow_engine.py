import functools
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import List

import numpy as np
import pandas as pd
import pypowsybl as pp
from pydantic import BaseModel

from opi.region import MIN_MONITORED_VOLTAGE_LEVEL, MONITORED_VOLTAGE_LEVEL_AREAS

# Fixed logger names (not __name__), as they appear in opi-logs
logger = logging.getLogger('loadflow_engine.security_analysis')
helper_logger = logging.getLogger('loadflow_engine.helper')

# Terminal side of a limit violation -> number in the side columns (i1, country2, ...)
SIDE_NUMBERS = {'ONE': 1, 'TWO': 2, 'THREE': 3}


def performance_counter(units='seconds'):
    """Counts performance of the function"""
    def decorator_performance_counter(func):
        @functools.wraps(func)
        def wrapper_performance_counter(*args, **kwargs):
            start_time = time.perf_counter()
            response = func(*args, **kwargs)
            duration = round(time.perf_counter() - start_time, 2)
            if units == 'minutes':
                duration = round(duration / 60, 2)  # counting by minutes
            helper_logger.info(f"Process {func.__name__!r} finished with duration: {duration} {units}", extra={'numeric_value': duration})
            return response
        return wrapper_performance_counter
    return decorator_performance_counter


def attr_to_dict(instance: object, sanitize_to_strings: bool = False):
    """
    Method to return class variables/attributes as dictionary
    Example: LimitViolation(subject_id='e49a61d1-632a-11ec-8166-00505691de36', subject_name='', limit_type=HIGH_VOLTAGE, limit=450.0, limit_name='', acceptable_duration=2147483647, limit_reduction=1.0, value=555.6890952917897, side=ONE)
    pypowsybl._pypowsybl.LimitViolation -> dict
    :param instance: class instance
    :param sanitize_to_strings: flag to convert attributes to string type
    :return: dict
    """

    def convert_value(value):
        if isinstance(value, datetime):
            return value.isoformat() if sanitize_to_strings else value
        elif isinstance(value, list):
            return [convert_value(item) for item in value]
        elif isinstance(value, dict):
            return {k: convert_value(v) for k, v in value.items()}
        elif hasattr(value, '__dict__'):
            return attr_to_dict(value, sanitize_to_strings)
        elif sanitize_to_strings:
            return str(value)
        return value

    attribs = [attr for attr in dir(instance) if (not callable(getattr(instance, attr)) and not attr.startswith("_"))]
    result_dict = {attr_key: convert_value(getattr(instance, attr_key)) for attr_key in attribs}

    return result_dict


def get_network_elements_by_ids(network: pp.network.Network,
                                id: List[str] | pd.Series,
                                all_attributes: bool = True,
                                attributes: List[str] = None,
                                **kwargs
                                ):

    # Convert list of ids into pd.Series
    if isinstance(id, list):
        id = pd.Series(id)

    # Identify type of requested elements
    identifiables = network.get_identifiables().reindex(id).dropna(how='all')

    # Log out not found ids
    missing_ids = id[~id.isin(identifiables.index)]
    if not missing_ids.empty:
        helper_logger.warning(f"Elements not found in network: {missing_ids.tolist()}")

    elements = []
    for type, gdf in identifiables.groupby('type'):
        single_type_df = get_network_elements(network=network,
                                              element_type=getattr(pp.network.ElementType, type),
                                              all_attributes=all_attributes,
                                              attributes=attributes,
                                              id=gdf.index,
                                              **kwargs
                                              )

        single_type_df['type'] = type
        elements.append(single_type_df)

    return pd.concat(elements) if elements else pd.DataFrame()


def get_network_elements(network: pp.network.Network,
                         element_type: pp.network.ElementType,
                         all_attributes: bool = True,
                         attributes: List[str] = None,
                         **kwargs
                         ):

    voltage_levels = network.get_voltage_levels(all_attributes=True).rename(columns={"name": "voltage_level_name"})
    substations = network.get_substations(all_attributes=True).rename(columns={"name": "substation_name"})

    elements = network.get_elements(element_type=element_type, all_attributes=all_attributes, attributes=attributes, **kwargs)

    # If requested element is VOLTAGE_LEVEL - just need to merge substation without any suffixes
    if element_type.name == 'VOLTAGE_LEVEL':
        elements = elements.merge(substations, left_on='substation_id', right_index=True, suffixes=(None, '_substation'))

    # If requested element is TIE_LINE it does not have voltage levels yet in returned dataframe
    if element_type.name == 'TIE_LINE':
        boundary_lines = network.get_boundary_lines()
        elements = elements.merge(boundary_lines['voltage_level_id'].rename('voltage_level_id1'),
                                  how='left', left_on='boundary_line1_id', right_index=True)
        elements = elements.merge(boundary_lines['voltage_level_id'].rename('voltage_level_id2'),
                                  how='left', left_on='boundary_line2_id', right_index=True)

    # Rest of elements which has voltage level in returned dataframe
    voltage_level_column_keys = elements.columns[elements.columns.str.contains('voltage_level')]
    if len(voltage_level_column_keys) == 1:
        elements = elements.merge(voltage_levels, left_on='voltage_level_id', right_index=True, suffixes=(None, '_voltage_level'))
        elements = elements.merge(substations, left_on='substation_id', right_index=True, suffixes=(None, '_substation'))
    else:
        for i, colkey in enumerate(voltage_level_column_keys):
            elements = elements.merge(voltage_levels.add_suffix(f"{i + 1}"), left_on=colkey, right_index=True, suffixes=(None, '_voltage_level'))
            elements = elements.merge(substations.add_suffix(f"{i + 1}"), left_on=f"substation_id{i + 1}", right_index=True, suffixes=(None, '_substation'))

    return elements


def get_slack_buses(network: pp.network.Network):

    slack_terminals = network.get_extension('slackTerminal')

    slack_buses = get_network_elements(network=network, element_type=pp.network.ElementType.BUS)
    slack_buses = slack_buses.loc[slack_terminals['bus_id']]

    return slack_buses


def get_connected_component_counts(network: pp.network.Network):
    return network.get_buses().connected_component.value_counts().to_dict()


@dataclass
class Parameters:
    """Voltage levels monitored in the security analysis"""
    min_monitored_voltage_level: float = MIN_MONITORED_VOLTAGE_LEVEL
    monitored_voltage_level_areas: List[str] = field(default_factory=lambda: list(MONITORED_VOLTAGE_LEVEL_AREAS))


class SecurityAnalysis:

    def __init__(self,
                 network: pp.network.Network,
                 contingencies: List[BaseModel],
                 assessed_elements: List[BaseModel],
                 lf_parameters: pp.loadflow.Parameters,
                 sa_parameters: pp.security.Parameters,
                 parameters: Parameters = Parameters(),
                 debug: bool = False,
                 ):

        self.network = network
        self.contingencies = contingencies
        self.assessed_elements = assessed_elements
        self.lf_parameters = lf_parameters
        self.sa_parameters = sa_parameters
        self.parameters = parameters
        self.debug = debug

        self.results = None
        self.loadflow = None
        self.present_igms = None
        self.available_contingencies = None
        self.available_assessed_elements = None
        self.available_assessed_voltage_levels = None

        # Create pypowsybl security analysis object
        self.ppsa = pp.security.create_analysis()

        # Get present IGMs in model
        self.get_present_igms()

        # Debug mode
        if self.debug:
            logger.warning(f"Application running in DEBUG mode")
            logger.setLevel(logging.DEBUG)

    @property
    def assessed_elements_df(self):
        return pd.DataFrame([ae.model_dump() for ae in self.assessed_elements])

    @property
    def contingencies_df(self):
        return pd.DataFrame([co.model_dump() for co in self.contingencies])

    def set_contingencies_to_network(self):
        logger.info(f"Setting contingencies to network model")

        # Set contingencies
        for _, contingency in self.available_contingencies.iterrows():
            if len(contingency.equipment) > 1:
                self.ppsa.add_multiple_elements_contingency(elements_ids=contingency.equipment,
                                                            contingency_id=contingency.mRID)
            else:
                self.ppsa.add_single_element_contingency(element_id=contingency.equipment[0],
                                                         contingency_id=contingency.mRID)

    def set_assessed_elements_to_network(self):
        logger.info(f"Setting monitored elements and voltage levels to network model")

        # Voltage levels to monitor
        voltage_levels = self.network.get_voltage_levels().merge(self.network.get_substations(all_attributes=True),
                                                                 left_on='substation_id', right_index=True)
        voltage_levels = voltage_levels[voltage_levels['nominal_v'] >= self.parameters.min_monitored_voltage_level]
        voltage_levels = voltage_levels[voltage_levels['country'].isin(self.parameters.monitored_voltage_level_areas)]
        self.available_assessed_voltage_levels = voltage_levels

        # Get the equipment type of assessed element (branch or 3w transformer)
        identifiables = self.network.get_identifiables().rename(columns={'type': 'equipment_type'})
        self.available_assessed_elements = self.available_assessed_elements.merge(identifiables,
                                                                                  left_on='equipment',
                                                                                  right_index=True)
        branches = self.available_assessed_elements[self.available_assessed_elements.equipment_type != 'THREE_WINDINGS_TRANSFORMER']
        transformers3w = self.available_assessed_elements[self.available_assessed_elements.equipment_type == 'THREE_WINDINGS_TRANSFORMER']

        # Add voltage levels and branches as monitored
        self.ppsa.add_monitored_elements(contingency_context_type=pp._pypowsybl.ContingencyContextType.ALL,
                                         voltage_level_ids=list(self.available_assessed_voltage_levels.index),
                                         branch_ids=list(branches.equipment),
                                         three_windings_transformer_ids=list(transformers3w.equipment),
                                         )

    def get_present_igms(self):
        present_igms = self.network.get_substations(all_attributes=True)['country'].unique().tolist()
        present_igms.sort(reverse=True)
        logger.info(f"Present IGMs in network model: {present_igms}")
        self.present_igms = present_igms

    def consistency_check(self):

        logger.info("Performing element mapping and consistency check with network model")

        # Getting all network elements
        contingencies = self.contingencies_df
        assessed_elements = self.assessed_elements_df
        consolidated = pd.concat([contingencies, assessed_elements]).equipment.explode().drop_duplicates()
        elements = get_network_elements_by_ids(network=self.network, id=consolidated.dropna().to_list())

        # Looking for contingencies in network model
        self.available_contingencies = contingencies[contingencies['equipment'].apply(lambda x: all(mrid in elements.index for mrid in x))]
        logger.debug(f"Available contingencies by present IGMs: {len(self.available_contingencies)}")

        # Log missing ordinary contingencies
        missing_contingencies = pd.concat([contingencies, self.available_contingencies]).drop_duplicates(subset='mRID',
                                                                                                         keep=False)
        for _, rowdata in missing_contingencies.iterrows():
            logger.warning(f"Missing element of {rowdata.type} contingency {rowdata['name']}: {rowdata.equipment}")

        # Disconnected elements are left out of their contingencies, a contingency without elements in service is dropped
        pp_available_contingencies = elements[elements.index.isin(self.available_contingencies.explode('equipment')['equipment'])]
        _connected_columns = [col for col in pp_available_contingencies.columns if 'connected' in col]
        connected_mask = pp_available_contingencies[_connected_columns].eq(False).any(axis=1)
        disconnected_ids = set(pp_available_contingencies.index[connected_mask])

        for el_id, rowdata in pp_available_contingencies[connected_mask].iterrows():
            connected = rowdata[rowdata.index.str.contains('connected')].dropna()
            logger.debug(f"Element {rowdata['name']} [mrid: {el_id}] out of service with terminals: {connected.to_dict()}")

        in_service = self.available_contingencies['equipment'].apply(lambda eq: [e for e in eq if e not in disconnected_ids])
        drop_mask = in_service.apply(len) == 0
        reduced_mask = ~drop_mask & (in_service.apply(len) < self.available_contingencies['equipment'].apply(len))

        for _, row in self.available_contingencies[drop_mask].iterrows():
            logger.debug(f"Contingency {row['name']} [mrid: {row['mRID']}] not applied, "f"contains disconnected element(s): {[e for e in row.equipment if e in disconnected_ids]}")
        for _, row in self.available_contingencies[reduced_mask].iterrows():
            logger.info(f"Contingency {row['name']} [mrid: {row['mRID']}] applied without disconnected element(s): {[e for e in row.equipment if e in disconnected_ids]}")

        self.available_contingencies = self.available_contingencies.assign(equipment=in_service)[~drop_mask]

        # Looking for assessed elements in network model
        self.available_assessed_elements = assessed_elements[assessed_elements.equipment.isin(elements.index)]
        logger.debug(f"Available assessed elements by present IGMs: {len(self.available_assessed_elements)}")

        # Log missing assessed elements in network model
        missing_assessed_elements = pd.concat([assessed_elements, self.available_assessed_elements]).drop_duplicates(subset='mRID', keep=False)
        for _, rowdata in missing_assessed_elements.iterrows():
            logger.warning(f"Missing assessed element: {rowdata['name']} [mrid: {rowdata.equipment}]")

    def stdout_slack_buses(self):
        slack_buses = get_slack_buses(network=self.network)
        for id, slack_bus in slack_buses.iterrows():
            logger.info(f"Network slack bus: {slack_bus[['name', 'substation_name', 'country']].to_dict()} [mrid: {id}]")

    def solve_load_flow(self, suspend_output: bool = False):
        logger.debug(f"Solving load flow for network model variant: {self.network.get_working_variant_id()}")

        # Updating loadflow parameter to automatic slack selection if defined area not in network model
        slack_country = self.lf_parameters.provider_parameters.get('slackBusCountryFilter', '')
        if slack_country and slack_country not in self.present_igms:
            self.lf_parameters.provider_parameters['slackBusCountryFilter'] = ''
            logger.warning(f"Defined slack country '{slack_country}' not exist in network model, defaulting to automatic selection")

        results = pp.loadflow.run_ac(network=self.network, parameters=self.lf_parameters)

        # If output not suspended - printing information about all network components results
        if not suspend_output:
            logger.info(f"Network components: {get_connected_component_counts(network=self.network)}")
            for result in results:
                if result.slack_bus_results:  # suspending output print for inactive islands (without slack generator)
                    result_dict = attr_to_dict(result)
                    logger.info(f"[COMPONENT {result_dict.get('connected_component_num')}] Load flow status: {result_dict.get('status').name}")
                    logger.debug(f"[COMPONENT {result_dict.get('connected_component_num')}] Load flow results: {result_dict}")

        return results

    @performance_counter(units='seconds')
    def pp_security_analysis(self):
        """Run internal pypowsybl AC N-1"""

        # Synchronize given lf_parameters to sa_parameters.load_flow_parameters
        logger.info("Synchronizing loadflow parameters to security analysis")
        self.sa_parameters.load_flow_parameters = self.lf_parameters

        logger.info("Starting security analysis")
        self.results = self.ppsa.run_ac(network=self.network, parameters=self.sa_parameters)

        # Pre-contingency results
        logger.debug(f"Pre-contingency results in entire network: {self.results.pre_contingency_result}")

        # Post-contingency results
        post_res = self.results.post_contingency_results
        logger.info(f"Contingencies simulated: {len(post_res)}")
        _co_converged = len({k: v for k, v in post_res.items() if v.status.name == 'CONVERGED'})
        logger.info(f"Contingencies converged: {_co_converged}")
        _co_diverged = {k: v for k, v in post_res.items() if v.status.name not in ('CONVERGED', 'NO_IMPACT')}
        for key, val in _co_diverged.items():
            _temp = self.available_contingencies.query(f"mRID == @key")
            logger.warning(f"Contingency diverged: {_temp['name'].unique().item()} [mrid: {key}] with status {val.status.name}")
        _total_violations = sum({k: len(v.limit_violations) for k, v in post_res.items()}.values())
        logger.debug(f"Total number of violations in entire network: {_total_violations}")

        # Reporting violations by each contingency
        if self.debug:
            for co_id, co_res in post_res.items():
                co_name = self.available_contingencies.loc[self.available_contingencies.mRID == co_id, 'name'].squeeze()
                logger.debug(f"Post-contingency results of contingency {co_name} [mrid: {co_id}]: {co_res.status.name}, VIOLATIONS COUNT={len(co_res.limit_violations)}")

    @staticmethod
    def set_base_case_violation_flags(violation: pd.Series) -> bool | None:
        if violation.limit_type in ['CURRENT', 'HIGH_VOLTAGE']:
            return True if violation.base_case_value_percent >= 100 else False
        elif violation.limit_type == 'LOW_VOLTAGE':
            return True if violation.base_case_value_percent <= 100 else False
        else:
            return None

    def get_limits(self):
        limits = self.network.get_operational_limits()
        limits = limits[limits["name"] == "permanent_limit"].copy()
        # Exctract element side values from index
        idx = limits.index
        limits["element_id"] = idx.get_level_values("element_id")
        limits["side"] = idx.get_level_values("side")
        limits["type"] = idx.get_level_values("type")

        limits = limits[["element_id", "side", "type", "value"]]
        limits = limits.set_index(["element_id"]).sort_index()
        limits_by_value = limits.pivot(columns=['side'])['value'].rename(
            columns={'NONE': 'limit', 'ONE': 'limit1', 'TWO': 'limit2', 'THREE': 'limit3'})
        limits_by_type = limits.pivot(columns=['side'])['type'].rename(
            columns={'NONE': 'limit_type', 'ONE': 'limit_type1', 'TWO': 'limit_type2', 'THREE': 'limit_type3'})
        limits = pd.concat([limits_by_value, limits_by_type], axis=1)
        # In case if one terminal elements does not have any limits defined in network model
        if "limit" in limits.columns and "limit_type" in limits.columns:
            limits["limit1"] = limits.get("limit1").combine_first(limits["limit"])
            limits["limit_type1"] = limits.get("limit_type1").combine_first(limits["limit_type"])
            limits = limits.drop(columns=[c for c in ("limit", "limit_type") if c in limits.columns])

        return limits

    @functools.cached_property
    def processed_limit_violations(self):

        # Reverting to single index dataframe
        limit_violations = self.results.limit_violations.reset_index()
        if limit_violations.empty:
            return limit_violations

        # Mapping violated element names
        mrid_name_map = get_network_elements_by_ids(network=self.network, id=limit_violations['subject_id'].drop_duplicates())['name']
        limit_violations['subject_name'] = limit_violations['subject_id'].map(mrid_name_map)

        # Mapping violated element types
        identifiables = self.network.get_identifiables()
        limit_violations = limit_violations.merge(identifiables.rename(columns={'type': 'subject_type'}),
                                                  left_on='subject_id', right_index=True, how='left')

        # Mapping contingency element names
        _contingencies_map = self.available_contingencies.set_index('mRID').name
        limit_violations['contingency_name'] = limit_violations['contingency_id'].map(_contingencies_map).fillna("")

        # Mapping substation/area to violations on nodes (voltage levels)
        substations = self.network.get_substations(all_attributes=True)
        substations.rename(columns={'name': 'substation_name', 'country': 'area'}, inplace=True)
        voltage_levels = self.network.get_voltage_levels()
        voltage_levels = voltage_levels.merge(substations[['area', 'substation_name']], left_on='substation_id', right_index=True)
        limit_violations = limit_violations.merge(voltage_levels[['area', 'substation_name', 'nominal_v']], left_on='subject_id', right_index=True, how='left')

        # Mapping substation/area to violations on branches (current violations)
        _branches = get_network_elements(network=self.network, element_type=pp.network.ElementType.BRANCH)
        _boundary_lines = get_network_elements(network=self.network, element_type=pp.network.ElementType.BOUNDARY_LINE)
        _3w_transformers = get_network_elements(network=self.network, element_type=pp.network.ElementType.THREE_WINDINGS_TRANSFORMER)
        _3w_transformers['type'] = '3W_TRANSFORMER'
        _boundary_lines = _boundary_lines.rename(columns={'substation_name': 'substation_name1', 'country': 'country1'})
        _boundary_lines['type'] = 'BOUNDARY_LINE'
        _elements = pd.concat([_branches, _boundary_lines, _3w_transformers])
        _relevant_columns = _elements.columns[_elements.columns.str.contains('substation_name|country|nominal_v', regex=True)]
        for side_key in [x for x in limit_violations.side.unique() if x != ""]:
            side_key_integer = SIDE_NUMBERS[side_key]
            mask = (limit_violations['side'] == side_key)
            limit_violations.loc[mask, 'area'] = limit_violations[mask].merge(_elements[_relevant_columns], left_on='subject_id', right_index=True)[f"country{side_key_integer}"]
            limit_violations.loc[mask, 'substation_name'] = limit_violations[mask].merge(_elements[_relevant_columns], left_on='subject_id', right_index=True)[f"substation_name{side_key_integer}"]
            limit_violations.loc[mask, 'nominal_v'] = limit_violations[mask].merge(_elements[_relevant_columns], left_on='subject_id', right_index=True)[f"nominal_v{side_key_integer}"]

        # Mapping base case load flow results to violations
        limit_violations['base_case_value'] = np.nan
        bc_bus_result = self.results.bus_results.reset_index().query("contingency_id == ''")
        bc_bus_result = bc_bus_result.sort_values(by='v_mag', ascending=False)
        bc_bus_result = bc_bus_result.drop_duplicates(subset='voltage_level_id', keep='first').set_index('voltage_level_id')
        limit_violations['base_case_value'] = limit_violations.merge(bc_bus_result['v_mag'], left_on='subject_id', right_index=True, how='left')['v_mag']
        bc_branch_result = self.results.branch_results.reset_index().query("contingency_id == ''").set_index('branch_id')
        bc_3wtr_result = self.results.three_windings_transformer_results.reset_index().query("contingency_id == ''").set_index('transformer_id')
        bc_branch_3wtr_result = pd.concat([bc_branch_result, bc_3wtr_result])
        for side_key in [x for x in limit_violations.side.unique() if x != ""]:
            side_key_integer = SIDE_NUMBERS[side_key]
            mask = (limit_violations['side'] == side_key)
            limit_violations.loc[mask, 'base_case_value'] = limit_violations[mask].merge(bc_branch_3wtr_result[f"i{side_key_integer}"],
                                                                                         how='left',
                                                                                         left_on='subject_id',
                                                                                         right_index=True)[f"i{side_key_integer}"]

        # Calculate violation value in percentage
        limit_violations['value_percent'] = limit_violations['value'] / limit_violations['limit'] * 100
        limit_violations['base_case_value_percent'] = limit_violations['base_case_value'] / limit_violations['limit'] * 100

        # Setting base case violation flag
        limit_violations.loc[:, 'base_case_violation'] = limit_violations.apply(self.set_base_case_violation_flags, axis=1)

        # Split reported limit violations on tie lines into boundary lines according side identification
        mask_one = (limit_violations['subject_type'] == 'TIE_LINE') & (limit_violations['side'] == 'ONE')
        mask_two = (limit_violations['subject_type'] == 'TIE_LINE') & (limit_violations['side'] == 'TWO')
        for col in ['subject_id', 'subject_name']:
            limit_violations.loc[mask_one, col] = limit_violations.loc[mask_one, col].str.split(r' \+ ').str[0]
            limit_violations.loc[mask_two, col] = limit_violations.loc[mask_two, col].str.split(r' \+ ').str[-1]

        # Filter our violations by monitored elements and voltage levels
        mask_monitored_branches = limit_violations['subject_id'].isin(self.available_assessed_elements.equipment)
        mask_monitored_voltage_levels = limit_violations['subject_id'].isin(self.available_assessed_voltage_levels.index)
        mask_tie_lines = limit_violations['subject_type'] == 'TIE_LINE'  # because in input data list it is as separate boundary lines
        limit_violations = limit_violations[mask_monitored_branches | mask_monitored_voltage_levels | mask_tie_lines]

        return limit_violations

    @functools.cached_property
    def processed_branch_results(self):
        """Includes 3W transformer results as well"""

        # Reverting to original dataframes
        branch_results = self.results.branch_results.reset_index().rename(columns={"branch_id": "subject_id"})
        tr3w_results = self.results.three_windings_transformer_results.reset_index().rename(columns={"transformer_id": "subject_id"})
        if not tr3w_results.empty:
            results = pd.concat([branch_results, tr3w_results]).reset_index().drop(columns='index')
        else:
            results = branch_results

        # Mapping violated element names
        mrid_name_map = get_network_elements_by_ids(network=self.network, id=results['subject_id'].drop_duplicates())['name']
        results['subject_name'] = results['subject_id'].map(mrid_name_map)

        # Mapping contingency element names
        _contingencies_map = self.available_contingencies.set_index('mRID').name
        results['contingency_name'] = results['contingency_id'].map(_contingencies_map).fillna("")

        # Mapping violated element limits
        limits = self.get_limits()
        results = results.merge(limits, left_on='subject_id', right_index=True)

        # Calculate branch loading in percent and set violation status flag by each terminal
        for colname in results.filter(regex=r'(i[1-3])').columns.sort_values():
            results[f's{colname[-1]}'] = np.sqrt(results[f'p{colname[-1]}']**2 + results[f'q{colname[-1]}']**2)
            results[f'loading_percent{colname[-1]}'] = results[colname] / results[f'limit{colname[-1]}'] * 100
            # Overwrite loading percent where APPARENT_POWER limits are used to calculate by S - total power
            results[f'loading_percent{colname[-1]}'] = np.where(results[f'limit_type{colname[-1]}'] == 'APPARENT_POWER',
                                                                results[f's{colname[-1]}'] / results[f'limit{colname[-1]}'] * 100,
                                                                results[f'loading_percent{colname[-1]}'])
            results[f'is_violation{colname[-1]}'] = results[f'loading_percent{colname[-1]}'] >= 100

        # Define common single attribute for loading percentage and is violation flag
        results['max_loading_percent'] = results.filter(regex=r'(loading_percent[1-3])').max(axis=1)
        results['is_violation'] = results.filter(regex=r'(is_violation[1-3])').any(axis=1)

        # Merge ids of branch terminals
        aliases = self.network.get_aliases().reset_index()
        aliases = aliases.pivot(index='id', columns='alias_type')['alias']
        results = results.merge(aliases, how='left', left_on='subject_id', right_index=True).dropna(axis=1, how='all')

        # Map attributes of country, substation and type
        _elements = get_network_elements_by_ids(network=self.network, id=results.subject_id.unique().tolist())
        _elements = _elements.filter(regex='country|substation_name|type')
        _elements = _elements.rename(columns={"type": "subject_type"})
        ## if monitored element list contained boundary lines - it have only country on substation name on one terminal
        if 'country' in _elements.columns and 'substation_name' in _elements.columns:
            try:
                _elements['substation_name1'] = _elements['substation_name1'].combine_first(_elements['substation_name'])
                _elements['country1'] = _elements['country1'].combine_first(_elements['country'])
            except KeyError:
                _elements['substation_name1'] = _elements['substation_name']
                _elements['country1'] = _elements['country']
            ## drop no longer relevant columns
            _elements = _elements.drop(['country', 'substation_name'], axis=1)
        results = results.merge(_elements, left_on='subject_id', right_index=True, how='left')

        # Column flow_transfer might have inf value - replace to Nan
        if 'flow_transfer' in results.columns:
            results['flow_transfer'] = results['flow_transfer'].replace([np.inf, -np.inf], np.nan)

        return results

    @functools.cached_property
    def processed_bus_results(self):
        """Method to post-process bus results dataframe by including additional supporting data"""

        # Reverting to original dataframe
        bus_results = self.results.bus_results.reset_index()

        # Mapping contingency element names
        bus_results['contingency_name'] = bus_results['contingency_id'].map(self.available_contingencies.set_index('mRID').name).fillna("")

        # Mapping busbar section names and ids
        busbars = self.network.get_busbar_sections().reset_index().set_index('bus_id')
        bus_results = bus_results.merge(busbars.name.rename('busbar_section_name'), how='left', left_on='bus_id', right_index=True)

        # Mapping attributes of country, substation and type
        _elements = get_network_elements_by_ids(network=self.network, id=bus_results.voltage_level_id.drop_duplicates())
        _elements = _elements.filter(regex='name|nominal_v|high_voltage_limit|low_voltage_limit|substation_name|country|type')
        bus_results = bus_results.merge(_elements, left_on='voltage_level_id', right_index=True, how='left')

        # Calculate bus voltage in percent and set violation status flags
        _high_voltage_mask = bus_results.v_mag >= bus_results.nominal_v
        bus_results['limit_type'] = np.where(_high_voltage_mask, 'HIGH_VOLTAGE', 'LOW_VOLTAGE')
        bus_results['v_mag_percent'] = np.where(_high_voltage_mask,
                                                bus_results.v_mag / bus_results.high_voltage_limit * 100,
                                                bus_results.low_voltage_limit / bus_results.v_mag * 100)
        _is_violation_mask = (bus_results.v_mag >= bus_results.high_voltage_limit) | (bus_results.v_mag <= bus_results.low_voltage_limit)
        bus_results['is_violation'] = np.where(_is_violation_mask, True, False)

        # Map elements connected to monitored buses
        terminals = self.network.get_terminals(attributes=['bus_id']).reset_index().set_index('bus_id')
        bus_results = bus_results.merge(terminals, how='left', left_on='bus_id', right_index=True)

        # Merge ids of terminals
        aliases = self.network.get_aliases().reset_index()
        aliases = aliases.pivot(index='id', columns='alias_type')['alias']
        aliases = aliases.filter(regex='Terminal[1-3]')
        bus_results = bus_results.merge(aliases, how='left', left_on='element_id', right_index=True).dropna(axis=1, how='all')
        bus_results = bus_results.reset_index().drop('index', axis=1)

        # Keep only one row per each bus
        bus_results = bus_results.drop_duplicates(subset=['contingency_id', 'operator_strategy_id', 'voltage_level_id', 'bus_id'])

        # Re-naming columns to have alignment between other datasets
        bus_results = bus_results.rename(columns={'voltage_level_id': 'subject_id', 'name': 'subject_name', 'type': 'subject_type'})

        return bus_results

    def get_processed_bus_results_rcp(self,
                                      only_violations: bool = False,
                                      subject_id_instead_terminal: bool = False) -> List:
        """
        Bus results converted to network code SecurityAnalysisResult profiles classes for
        RCP - regional coordination processes

        subject_id_instead_terminal - return voltage level id instead of CGMES ACDCTerminal id
        """
        from nc_data_exchange.profiles import SecurityAnalysisResult

        bus_results_rcp = []

        bus_results = self.processed_bus_results.round(2)
        bus_results = bus_results.replace('', None)
        bus_results = bus_results.where(pd.notna(bus_results), None)
        bus_results = bus_results.replace(r'^_+', '', regex=True)  # remove leading underscores

        # Take into account only violations (also need to keep base case values)
        if only_violations:
            base_case_results = bus_results[bus_results.contingency_id.isna()]
            violations = bus_results[bus_results.is_violation]
            bus_results = pd.concat([base_case_results[base_case_results.bus_id.isin(violations.bus_id)], violations])
            bus_results = bus_results.drop_duplicates()  # ensure that there are no duplicates

        # Convert dataframe to list of dict to increase performance
        bus_results = bus_results.to_dict('records')

        for data in bus_results:

            # Check whether it is for base case or contingency case
            contingency_id = data['contingency_id']
            if pd.notna(contingency_id) and contingency_id:
                ReferencedPowerFlowResult = SecurityAnalysisResult.ContingencyPowerFlowResult
            else:
                ReferencedPowerFlowResult = SecurityAnalysisResult.BaseCasePowerFlowResult

            # Processing bus results
            power_flow_result = ReferencedPowerFlowResult(
                atTime=f"{self.network.case_date.replace(tzinfo=None).isoformat()}Z",
                isViolation=data[f"is_violation"],
                value=data[f"v_mag_percent"],
                absoluteValue=data[f"v_mag"],
                valueV=data[f"v_mag"],
                ACDCTerminal=data["subject_id"],
                ReportedByRegion=data[f"country"],
                Contingency=data["contingency_id"],
                # Custom attributes
                EquipmentName=data["subject_name"],
                Substation=data[f"substation_name"],
                OperationalLimitValue=data[f"high_voltage_limit"] if data['limit_type'] == 'HIGH_VOLTAGE' else data[f"low_voltage_limit"],
            )
            if subject_id_instead_terminal:
                power_flow_result.ACDCTerminal = data['subject_id']
            bus_results_rcp.append(power_flow_result)

        return bus_results_rcp

    @performance_counter(units='seconds')
    def run_security_analysis(self):

        # LF parameters are shared by all timestamps of a run: the slack country filter cleared for this model is restored
        slack_country = self.lf_parameters.provider_parameters.get('slackBusCountryFilter')
        try:
            # Solve load flow for network model
            self.loadflow = self.solve_load_flow()
            if self.loadflow[0].status.value:
                logger.error(f"Terminating security analysis due to divergence in main island")
                return "DIVERGED"
            self.stdout_slack_buses()

            # Perform contingencies and assessed elements consistency check with network model
            self.consistency_check()

            # Import contingencies and assessed elements to network model
            self.set_contingencies_to_network()
            self.set_assessed_elements_to_network()

            # Running built-in pypowsybl security analysis (N-1 calculation)
            self.pp_security_analysis()
        finally:
            if slack_country:
                self.lf_parameters.provider_parameters['slackBusCountryFilter'] = slack_country

        # Log identified violations counts
        violations = self.processed_limit_violations
        count_of_pre_contingency = len(violations[violations.contingency_id == ''])
        count_of_post_contingency = len(violations[violations.contingency_id != ''])
        logger.info(f"Pre-contingency number of violations: {count_of_pre_contingency}")
        logger.info(f"Post-contingency number of violations: {count_of_post_contingency}")

        return "SUCCESS"
