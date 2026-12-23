import inspect
import json
import logging
import math
import os
import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import List, Optional

from lxml import etree
from pydantic import BaseModel, Field, field_serializer, model_validator
from rdflib import Graph, URIRef, Literal
from rdflib.namespace import RDF

# Fixed logger name (not __name__), as it appears in opi-logs
logger = logging.getLogger('nc_data_exchange.profile_constructor')

DEFAULT_NS_PREFIX = 'brcc'
DEFAULT_NS_URI = 'https://baltic-rcc.eu/ns/brcc-nc#'
RESOURCE_PREFIXES = ['http:', 'https:', '#_']
CLASS_ID_ATTRIBUTES = ['mRID', 'identifier']
NS_SERIALIZE_WITHOUT_CLASS_NOTATION = ['dcat', 'dcterms', 'prov']

# Area short name -> area EIC, for PowerFlowResult.ReportedByRegion
AREA_EICS = {'LT': '10YLT-1001A0008Q', 'LV': '10YLV-1001A00074', 'EE': '10Y1001A1001A39I', 'PL': '10YPL-AREA-----S',
             'BE': '10YBE----------2', 'NL': '10YNL----------L', 'BALTIC': '10Y1001C--00120B', 'CORE': '10Y1001C--00059P'}


class ProfileKeywords(Enum):
    SAR = "SecurityAnalysisResult"


class Model(BaseModel):
    profile_name: ProfileKeywords = Field(exclude=True)

    # ns:dcterms
    identifier: uuid.UUID = Field(default_factory=lambda: uuid.uuid4())
    description: Optional[str] = None
    title: Optional[str] = None
    conformsTo: Optional[str] = None  # possible not to be defined for Boundary profile
    publisher: Optional[str] = None
    accessRights: Optional[str] = "Confidential"
    spatial: Optional[str] = None
    references: Optional[List[str]] = None

    # ns:eumd
    applicationSoftware: Optional[str] = "BALTIC RCC CUSTOM"

    # ns:prov
    wasGeneratedBy: Optional[str] = None  # {PROCESS}-{TIMEFRAME}-{RUN}-{PROFILE_KEYWORD} ex. "CSA-1D-08-SAR"

    # ns:md
    scenarioTime: Optional[str] = None
    created: str = Field(default_factory=lambda: f"{datetime.utcnow().replace(microsecond=0).isoformat()}Z")

    # ns:dcat
    version: str = Field(default="1", max_length=3)
    startDate: Optional[str] = None
    endDate: Optional[str] = None
    keyword: Optional[str] = None

    @field_serializer('identifier')
    def urn(self, value):
        return value.urn

    @field_serializer('wasGeneratedBy', when_used='unless-none')
    def resource(self, value):
        return f"https://energy.referencedata.eu/{value}"

    @field_serializer('publisher', when_used='unless-none')
    def resource_eic(self, value):
        return f"https://energy.referencedata.eu/EIC/{value}"

    @field_serializer('accessRights', when_used='unless-none')
    def resource_confidentiality(self, value):
        return f"https://energy.referencedata.eu/Confidentiality/{value}"

    def model_post_init(self, __context) -> None:

        if self.description is None:
            self.description = f"Instance of {self.profile_name.value} profile"

        if self.title is None:
            self.title = f"{self.created}_{self.profile_name.name}_{str(uuid.uuid4()).split('-')[0]}"

        if self.conformsTo is None:
            self.conformsTo = f"https://ap.cim4.eu/{self.profile_name.value}/2.3"

        if self.keyword is None:
            self.keyword = f"{self.profile_name.name}"


class FullModel(Model):
    pass


class PowerFlowResult(BaseModel):
    atTime: str
    isViolation: bool
    value: Optional[float] = None
    absoluteValue: Optional[float] = None
    valueA: Optional[float] = None
    valueV: Optional[float] = None
    valueAngle: Optional[float] = None
    valueVA: Optional[float] = None
    valueVAR: Optional[float] = None
    valueW: Optional[float] = None
    ACDCTerminal: str = Field(max_length=36, min_length=36)
    OperationalLimit: Optional[str] = Field(default=None, max_length=36, min_length=36)
    ReportedByRegion: Optional[str] = None

    # Custom local attributes which is not in profile specification
    OperationalLimitValue: Optional[float] = None
    EquipmentName: Optional[str] = None
    Substation: Optional[str] = None

    @model_validator(mode='before')
    @classmethod
    def replace_nan_to_none(cls, data):
        for k, v in data.items():
            if isinstance(v, float) and math.isnan(v):
                data[k] = None

        return data

    @field_serializer('ReportedByRegion', when_used='unless-none')
    def resource_eic_area(self, value):
        return f"https://energy.referencedata.eu/EIC/{AREA_EICS.get(value, 'UNDEFINED')}"


class ContingencyPowerFlowResult(PowerFlowResult):
    Contingency: str = Field(max_length=36, min_length=36)


class BaseCasePowerFlowResult(PowerFlowResult):
    pass


class Profile:

    def __init__(self, profile_name):
        self.profile_name = profile_name
        self.graph = Graph()
        self.nm = self.graph.namespace_manager

        # Bind custom local Baltic RCC namespace
        self.nm.bind(prefix=DEFAULT_NS_PREFIX, namespace=DEFAULT_NS_URI)

        logger.info(f"Constructing network code profile: {self.profile_name}")

        # Read profile RDF schema (RDFS)
        self.rdfs = self.load_rdfs(profile_name=self.profile_name)

    @property
    def rdf_pretty_xml(self) -> str:
        return self.graph.serialize(format='pretty-xml', max_depth=1)

    @property
    def xml_tree(self):
        return etree.fromstring(self.rdf_pretty_xml.encode('utf-8'))

    @staticmethod
    def generate_mrid() -> str:
        return f"{uuid.uuid4()}"

    @staticmethod
    def get_attrib_full_key_name(instance: object, attrib_name: str) -> str:
        """Method to identify class to which belongs attribute and return full key name. Ex:
        argument attrib_name: mRID
        return: 'IdentifiedObject.mRID'
        """
        instance_inheritance_tree = inspect.getmro(instance.__class__)
        for cls in instance_inheritance_tree[:-1]:  # last mro object is always generic 'object' class
            exists = cls.__annotations__.get(attrib_name, None)
            if exists:
                return f"{cls.__name__}.{attrib_name}"
        else:
            return attrib_name

    def load_rdfs(self, profile_name: str):
        rdfs_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), f"rdfs/rdfs_{profile_name}.json")
        with open(rdfs_path, "r") as rdfs_file:
            rdfs = json.load(rdfs_file)
            rdfs = rdfs[next(iter(rdfs))]

        # Binding namespaces from RDF schema
        nsmap = rdfs.get('NamespaceMap', None)
        self.bind_namespaces(namespaces=nsmap)

        return rdfs

    def bind_namespaces(self, namespaces: dict):
        for nskey, nsval in namespaces.items():
            self.nm.bind(nskey, nsval, replace=True)

    def get_namespace_key(self, ns_value) -> str:
        for prefix, value in dict(self.nm.namespaces()).items():
            if ns_value == str(value):
                return prefix
        else:
            logger.warning(f"Prefix not found of namespace: {ns_value}")
            return str()

    def add_document_header(self, **kwargs):
        """
        Adding FullModel header metadata to graph
        :return: nothing
        """
        # Converting datetime objects if necessary
        for key, val in kwargs.items():
            if isinstance(val, datetime):
                kwargs[key] = val.astimezone(timezone.utc).replace(tzinfo=None).isoformat()

        # Read profile RDF schema (RDFS)
        rdfs = self.load_rdfs(profile_name='DocumentHeader')

        # Creating FullModel document header instances
        header = FullModel(profile_name=self.profile_name, **kwargs)
        self.add_element(element=header, rdfs=rdfs)

    def add_element(self, element: object, rdfs: dict = None):
        """
        Method to add model instance to graph
        :param element: model instance
        :param rdfs: RDF schema in dict format. If None - uses rdfs from Profile class instance
        :return:
        """
        # Convert model to dictionary
        attributes = element.model_dump(exclude_none=True)

        # Check if given element has mRID or identifier attribute, if not - generate random
        for key in CLASS_ID_ATTRIBUTES:
            class_mrid = attributes.get(key, None)
            if class_mrid:
                break
        else:
            class_mrid = self.generate_mrid()

        # Define relevant rdfs
        if not rdfs:
            rdfs = self.rdfs  # getting from class instance

        # Add class to rdf graph
        class_name = element.__class__.__name__
        logger.debug(f"Adding class to graph: {class_name} [mrid: {class_mrid}]")
        class_config = rdfs.get(class_name, None)
        if not class_config:
            logger.debug(f"RDFS configuration not defined for class: {class_name}")

        class_ns = class_config.get('namespace', None)
        if not class_ns:
            class_ns = DEFAULT_NS_URI
            logger.debug(f"For class {class_name} using default local namespace: {class_ns}")

        # add _ prefix if identifier is not an urn:uuid
        class_subject = URIRef(f"_{class_mrid}") if not class_mrid.startswith('urn:') else URIRef(class_mrid)
        class_predicate = RDF.type
        class_object = URIRef(f"{class_ns}{class_name}")

        self.graph.add((class_subject, class_predicate, class_object))

        # Add attributes to class on rdf graph
        for attrib_key, attrib_val in attributes.items():

            # Ignore attribute which is empty string
            if isinstance(attrib_val, str) and not attrib_val:
                logger.debug(f"Ignoring attribute {attrib_key} with value: empty string")
                continue

            # Getting configuration from rdfs
            full_attrib_name = self.get_attrib_full_key_name(element, attrib_key)
            # trying to get rdfs config firstly by full attribute name (class_name.attribute_name), then only by attribute name
            for key in [full_attrib_name, attrib_key]:
                attrib_config = rdfs.get(key)
                if attrib_config:
                    break
            else:
                logger.debug(f"RDFS configuration not defined for attribute: {full_attrib_name}")
                attrib_config = {}

            attrib_ns = attrib_config.get('namespace', None)
            if not attrib_ns:
                attrib_ns = DEFAULT_NS_URI
                logger.debug(f"For attribute {full_attrib_name} using default local namespace: {attrib_ns}")

            # Define whether to use {Class} notation in attribute tag
            # Some header attributes should be serialized without class notation
            attrib_ns_prefix = self.get_namespace_key(attrib_ns)
            if attrib_ns_prefix in NS_SERIALIZE_WITHOUT_CLASS_NOTATION:
                attrib_name = attrib_key
            else:
                attrib_name = full_attrib_name

            attrib_predicate = URIRef(f"{attrib_ns}{attrib_name}")

            # Check whether attribute value is not a list - add it to list to be able to implement loop
            if not isinstance(attrib_val, list):
                attrib_val = [attrib_val]

            # Running loop to add attribute values
            for value in attrib_val:

                # From rdfs define what is attribute value prefix
                prefix = attrib_config.get('attrib', {'value_prefix': ''}).get('value_prefix')

                # Check whether attribute value is instance of pydantic BaseModel class
                if isinstance(getattr(element, attrib_key), BaseModel):
                    value = f"{value.get('mRID')}"

                # If it is Enum class object, applying conversion to string
                if isinstance(value, Enum):
                    value = f"{value}"

                if isinstance(value, str) and value.startswith(tuple(RESOURCE_PREFIXES)):
                    attrib_object = URIRef(value)
                elif prefix:
                    attrib_object = URIRef(f"{prefix}{value}")
                else:
                    attrib_object = Literal(value)

                logger.debug(f"Adding class attribute: {(attrib_predicate.fragment, attrib_object.__str__())}")
                self.graph.add((class_subject, attrib_predicate, attrib_object))

    def get_profile_xml(self, fix_rdf_about: bool = False, remove_rdf_datatype: bool = False) -> bytes:
        """
        Method to export graph to RDF XML file with additional fixes
        :param fix_rdf_about: replaces rdf:about by rdf:ID and add leading underscore to mRID
        :param remove_rdf_datatype: removes rdf:datatype attributes from all elements
        :return: profile in xml string format
        """
        logger.info(f"Serializing graph to rdfxml")

        # Getting xml tree from graph
        tree = self.xml_tree

        if fix_rdf_about:
            logger.debug(f"Replacing rdf:about by rdf:ID")
            for instance in tree.findall('*'):
                # Skip FullModel header instance
                if 'FullModel' in instance.tag:
                    continue
                for key, val in instance.attrib.items():
                    if 'about' in key:
                        instance.attrib.pop(key)
                        updated_key = key.replace('about', 'ID')
                        instance.set(updated_key, val)

        if remove_rdf_datatype:
            logger.debug(f"Removing attributes datatype definitions")
            elements = tree.findall(".//*[@rdf:datatype]", tree.nsmap)
            for element in elements:
                element.attrib.clear()

        # Fixing xml order by bringing header to first position and sorting other classes
        tree[:] = sorted(tree, key=lambda x: x.tag)
        header = tree.find(".//md:FullModel", tree.nsmap)
        tree.remove(header)
        tree.insert(0, header)

        return etree.tostring(tree, pretty_print=True, xml_declaration=True, encoding='UTF-8')
