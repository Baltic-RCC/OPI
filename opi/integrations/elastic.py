import datetime
import json
import logging
import sys
from typing import List

import pandas as pd
import requests
from elasticsearch import Elasticsearch

logger = logging.getLogger(__name__)


class Elastic:

    def __init__(self,
                 server: str,
                 api_key: str,
                 request_timeout: int = 30,
                 max_retries: int = 1):

        self.server = server
        self.api_key = api_key

        self.max_retries = max_retries
        self.request_timeout = request_timeout

        self.client = Elasticsearch(self.server, api_key=self.api_key, verify_certs=False,
                                    request_timeout=request_timeout, max_retries=max_retries)

    @staticmethod
    def send_to_elastic(index: str,
                        json_message: dict,
                        server: str,
                        api_key: str,
                        iso_timestamp: str | None = None,
                        index_rollover: bool = True):
        """
        Method to send single message to ELK
        :param index: index pattern in ELK
        :param json_message: message in json format
        :param server: url of ELK server
        :param api_key: ELK API key
        :param iso_timestamp: message timestamp
        :param index_rollover: if true, adds monthly indication to index name
        :return: response
        """

        # Creating timestamp value if it is not provided in function call
        if not iso_timestamp:
            iso_timestamp = datetime.datetime.utcnow().isoformat(sep="T")

        json_message["@timestamp"] = iso_timestamp

        if index_rollover:
            index = f"{index}-{datetime.datetime.today():%Y%m}"
        url = f"{server}/{index}/_doc"

        if json_message.get('args', None):
            json_message.pop('args')
        json_data = json.dumps(json_message, default=str, ensure_ascii=True, skipkeys=True)
        headers = {"Authorization": f"ApiKey {api_key}", "Content-Type": "application/json"}
        response = requests.post(url=url, data=json_data.encode(), headers=headers, verify=False)
        if json.loads(response.content).get('error'):
            logger.error(f"Send to Elasticsearch responded with error: {response.text}")

        return response

    @staticmethod
    def send_to_elastic_bulk(index: str,
                             json_message_list: List[dict],
                             server: str,
                             api_key: str,
                             batch_size: int = 20000,
                             iso_timestamp: str | None = None,
                             index_rollover: bool = True):
        """
        Method to send bulk message to ELK
        :param index: index pattern in ELK
        :param json_message_list: list of messages in json format
        :param server: url of ELK server
        :param api_key: ELK API key
        :param batch_size: maximum number of NDJSON lines per request, two per document
        :param iso_timestamp: timestamp to be included in documents
        :param index_rollover: if true, adds monthly indication to index name
        :return: True if every request succeeded
        """

        # Creating timestamp value if it is not provided in function call
        if not iso_timestamp:
            iso_timestamp = datetime.datetime.utcnow().isoformat(sep="T")

        json_message_list = [{**element, '@timestamp': iso_timestamp} for element in json_message_list]

        if index_rollover:
            index = f"{index}-{datetime.datetime.today():%Y%m}"
        url = f"{server}/{index}/_bulk"

        json_message_list = [value for element in json_message_list for value in
                             ({"index": {"_index": index}}, element)]

        response_list = []
        for batch in range(0, len(json_message_list), batch_size):
            headers = {"Authorization": f"ApiKey {api_key}", "Content-Type": "application/x-ndjson"}
            data = "".join(f"{json.dumps(line, default=str)}\n" for line in json_message_list[batch:batch + batch_size])
            response = requests.post(url=url,
                                     data=data.encode(),
                                     timeout=None,
                                     headers=headers,
                                     verify=False)
            if json.loads(response.content).get('errors'):
                logger.error(f"Send to Elasticsearch responded with errors: {response.text}")
            response_list.append(response.ok)

        return all(response_list)

    def get_docs_by_query(self, index: str, query: dict, size: int | None = None, return_df: bool = True):

        # Validate index definition to be able to search all index by pattern
        if "*" not in index:
            index = f"{index}*"

        response = self.client.search(index=index, query=query, size=size)
        response = response['hits']['hits']
        if return_df:
            response = pd.json_normalize(response)
            response.columns = response.columns.astype(str).map(lambda x: x.replace("_source.", ""))

        return response


class ElkLoggingHandler(logging.StreamHandler):

    def __init__(self, elk_server: str, api_key: str, index: str):
        """
        Initialize ELK logging handler
        :param elk_server: url of ELK stack server
        :param api_key: ELK API key
        :param index: ELK index, without monthly indication
        """
        super().__init__(sys.stdout)
        self.server = elk_server
        self.api_key = api_key
        self.index = index
        self.connected = self.elk_connection()

        # Sends every record that reaches it, the root logger level filters
        self.setLevel(logging.DEBUG)

    def elk_connection(self):
        try:
            headers = {"Authorization": f"ApiKey {self.api_key}"}
            response = requests.get(self.server, timeout=5, headers=headers, verify=False)
            if response.status_code == 200:
                logger.info(f"Connection to {self.server} successful")
                return True
            else:
                logger.warning(f"ELK server response: [{response.status_code}] {response.reason}. Disabling ELK logging.")
        except requests.exceptions.ConnectTimeout:
            logger.warning(f"ELK server {self.server} does not responding with ConnectTimeout error. Disabling ELK logging.")
        except Exception as e:
            logger.warning(f"ELK server {self.server} returned unknown error: {e}")

    def elk_formatter(self, record):
        elk_record = dict(record.__dict__)
        elk_record['msg'] = record.getMessage()

        return elk_record

    def emit(self, record):
        elk_record = self.elk_formatter(record=record)

        Elastic.send_to_elastic(index=self.index,
                                json_message=elk_record,
                                server=self.server,
                                api_key=self.api_key,
                                index_rollover=False)
