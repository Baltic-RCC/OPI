import pika


class BlockingClient:

    def __init__(self, host: str, port: int, username: str, password: str):
        self.connection_params = {
            'host': host,
            'port': port,
            'credentials': pika.PlainCredentials(username, password)
        }
        self._connect()

    def _connect(self):
        self.connection = pika.BlockingConnection(
            pika.ConnectionParameters(**self.connection_params)
        )
        self.publish_channel = self.connection.channel()

    def publish(self, payload: bytes | str, exchange_name: str, headers: dict | None = None, routing_key: str = ''):
        self.publish_channel.basic_publish(
            exchange=exchange_name,
            routing_key=routing_key,
            body=payload,
            properties=pika.BasicProperties(
                headers=headers
            )
        )

    def close(self):
        if self.connection.is_open:
            self.connection.close()
