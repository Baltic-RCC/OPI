import logging
from copy import deepcopy
from enum import Enum as _PyEnum

import pypowsybl

from opi.integrations.elastic import Elastic

logger = logging.getLogger(__name__)


class LoadflowSettingsManager:
    """Load flow parameters stored in Elasticsearch under a settings keyword, built as pypowsybl Parameters.

    Raises when the settings can't be retrieved, the caller decides the fallback.
    """

    def __init__(self,
                 elastic_server: str,
                 elastic_api_key: str,
                 settings_keyword: str,
                 elastic_index: str = 'config-lf-parameters',
                 ):

        self.elastic_server = elastic_server
        self.elastic_api_key = elastic_api_key
        self.elastic_index = elastic_index
        self.settings_keyword = settings_keyword

        self.config = self._get_defaults_from_elastic()

    def _get_defaults_from_elastic(self) -> dict:
        client = Elastic(server=self.elastic_server, api_key=self.elastic_api_key).client
        logger.info(f"Retrieving base loadflow settings from Elasticsearch with key: {self.settings_keyword}")
        response = client.get(index=self.elastic_index, id=self.settings_keyword)

        return response.raw["_source"]

    def _resolve_enums(self, lf_params: dict):
        """Map enum-looking strings to real pypowsybl enums for known fields.
        Does NOT mutate self.config; operates on the provided dict.
        Accepts:
          - 'UNIFORM_VALUES' (name)
          - 'VoltageInitMode.UNIFORM_VALUES' (qualified)
          - value equality with member.value
        Case-insensitive on names.
        """
        enum_map = {
            'voltage_init_mode': pypowsybl.loadflow.VoltageInitMode,
            'balance_type': pypowsybl.loadflow.BalanceType,
            'connected_component_mode': pypowsybl.loadflow.ConnectedComponentMode,
            'component_mode': pypowsybl.loadflow.ComponentMode,
        }

        out = deepcopy(lf_params)

        for key, enum_cls in enum_map.items():
            val = out.get(key)
            if isinstance(val, _PyEnum):
                continue
            if isinstance(val, str):
                s = val.strip()
                # strip optional qualifier "EnumClass."
                if "." in s:
                    s = s.split(".")[-1]

                # 1) direct attribute lookup (handles typical Python Enums)
                for candidate in (s, s.upper(), s.lower()):
                    if hasattr(enum_cls, candidate):
                        out[key] = getattr(enum_cls, candidate)
                        break
                else:
                    # 2) iterate members and match by name (case-insensitive)
                    try:
                        for member in enum_cls:
                            if getattr(member, "name", str(member)).upper() == s.upper():
                                out[key] = member
                                break
                        else:
                            # 3) fallback: match by value string
                            for member in enum_cls:
                                if str(getattr(member, "value", "")) == val:
                                    out[key] = member
                                    break
                    except TypeError:
                        # some foreign enums might not be iterable
                        pass
        return out

    def build_pypowsybl_parameters(self):
        lf_params = deepcopy(self.config.get('LF_PARAMETERS', {}))
        lf_params['provider_parameters'] = deepcopy(self.config.get('LF_PROVIDER', {}))
        # Convert enum strings to actual enums for known fields
        lf_params = self._resolve_enums(lf_params)
        return pypowsybl.loadflow.Parameters(**lf_params)
