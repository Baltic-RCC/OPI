import functools
import logging
import mimetypes
import time
from datetime import datetime, timedelta
from io import BytesIO
from xml.etree import ElementTree

import minio
import requests
import urllib3

urllib3.disable_warnings()

logger = logging.getLogger(__name__)


def renew_authentication_token(func):
    @functools.wraps(func)
    def wrapper(self, *args, **kwargs):
        if datetime.utcnow() >= self.token_expiration - timedelta(seconds=self.token_renew_margin):
            logger.warning("Authentication token going to expire soon, renewing token")
            self._create_client()
        return func(self, *args, **kwargs)

    return wrapper


class ObjectStorage:

    def __init__(self,
                 server: str,
                 username: str,
                 password: str,
                 token_renew_margin: int = 120,
                 maxsize: int = 50,
                 sleep_duration: int = 2):
        self.server = server
        self.username = username
        self.password = password
        self.token_renew_margin = token_renew_margin
        self.sleep_duration = sleep_duration
        self.token_expiration = datetime.utcnow()
        self.http_client = urllib3.PoolManager(maxsize=maxsize, cert_reqs='CERT_NONE')

        self._create_client()

    def _create_client(self):
        """Connect to Minio"""
        credentials = self._get_credentials()
        self.token_expiration = datetime.fromisoformat(credentials['Expiration']).replace(tzinfo=None)
        self.client = minio.Minio(endpoint=self.server,
                                  access_key=credentials['AccessKeyId'],
                                  secret_key=credentials['SecretAccessKey'],
                                  session_token=credentials['SessionToken'],
                                  secure=True,
                                  http_client=self.http_client,
                                  )

    def _get_credentials(self, action: str = "AssumeRoleWithLDAPIdentity", version: str = "2011-06-15"):
        """
        Method to get temporary credentials for LDAP user
        :param action: string of action
        :param version: version
        :return: dictionary with authentication details
        """
        params = {
            "Action": action,
            "LDAPUsername": self.username,
            "LDAPPassword": self.password,
            "Version": version,
            "DurationSeconds": '3600',
        }

        last_error = None

        for attempt in range(1, 4):
            response = None
            try:
                response = requests.post(f"https://{self.server}", params=params, verify=False, timeout=30)
                logger.debug(f"MinIO auth response received, attempt {attempt}, HTTP status={response.status_code}")

                root = ElementTree.fromstring(response.content)

                # Handle MinIO error response
                err = root.find(".//{*}Error")
                if err is not None:
                    code = err.findtext("{*}Code")
                    message = err.findtext("{*}Message")
                    request_id = root.findtext(".//{*}RequestId")

                    last_error = (
                        f"STS error: Code={code}, "
                        f"Message={message}, "
                        f"RequestId={request_id}"
                    )

                    logger.warning(f"MinIO auth failed on attempt {attempt}: {last_error}")

                    if attempt < 3:
                        logger.info(f"Retrying credential request in {self.sleep_duration} s")
                        time.sleep(self.sleep_duration)
                        continue

                    raise RuntimeError(last_error)

                # Handle non-200 HTTP response without STS Error XML
                if response.status_code != 200:
                    last_error = (
                        f"HTTP error: status={response.status_code}, "
                        f"body={response.content!r}"
                    )

                    logger.warning(f"MinIO HTTP error on attempt {attempt}: {last_error}")

                    if attempt < 3:
                        logger.info(f"Retrying credential request in {self.sleep_duration} s")
                        time.sleep(self.sleep_duration)
                        continue

                    raise RuntimeError(last_error)

                credentials = {}
                et = root.find("{*}AssumeRoleWithLDAPIdentityResult/{*}Credentials")
                if et is None:
                    raise RuntimeError(f"Credentials not found in response: {response.content!r}")

                for element in et:
                    credentials[element.tag.split('}')[-1]] = element.text

                return credentials

            except requests.RequestException as e:
                last_error = f"Request failed: {e}"
                raise RuntimeError(last_error) from e

            except ElementTree.ParseError as e:
                body = response.content if response is not None else b""
                last_error = (
                    f"Failed to parse XML response: {e}. "
                    f"Response body: {body!r}"
                )

                raise RuntimeError(last_error) from e

        raise RuntimeError(last_error or "Failed to get credentials")

    @renew_authentication_token
    def upload_object(self, file_path_or_file_object: BytesIO, bucket_name: str):
        """
        Method to upload file to Minio storage
        :param file_path_or_file_object: BytesIO object, its name is the object path in the bucket
        :param bucket_name: bucket name
        :return: response from Minio
        """
        file_object = file_path_or_file_object
        length = file_object.getbuffer().nbytes

        # Just to be sure that pointer is at the beginning of the content
        file_object.seek(0)

        response = self.client.put_object(
            bucket_name=bucket_name,
            object_name=file_object.name,
            data=file_object,
            length=length,
            content_type=mimetypes.guess_type(file_object.name)[0],
        )

        return response

    @renew_authentication_token
    def download_object(self, bucket_name: str, object_name: str):
        try:
            object_name = object_name.replace("//", "/")
            file_data = self.client.get_object(bucket_name, object_name)
            try:
                return file_data.read()
            finally:
                # get_object returns a raw urllib3 response, release it back to the pool explicitly
                file_data.close()
                file_data.release_conn()

        except minio.error.S3Error as err:
            logger.error(f"Failed to download object '{object_name}' from bucket '{bucket_name}': {err}", exc_info=True)

    @renew_authentication_token
    def list_objects(self, bucket_name: str, prefix: str | None = None, recursive: bool = False):
        """Return objects of specified bucket, listed lazily"""
        return self.client.list_objects(bucket_name, prefix=prefix, recursive=recursive, include_user_meta=True)
