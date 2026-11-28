'''Publisher: Send the formatted data to the MQTT broker client'''
import json, os
import paho.mqtt.client as mqtt
from .metrics import MetricData

class PahoJsonPublisher:
    '''Debug/verification publisher: plain JSON on human-readable topics to verify connection.'''
    def __init__(self, client=None):
        # client injectable for tests; real build from env
        self._client = client or self._build_client()
    
    def _build_client(self):
        c = mqtt.Client()
        c.username_pw_set(os.environ.get('MQTT_USER'), os.environ.get('MQTT_PASS'))
        c.connect(os.environ.get('MQTT_HOST', 'localhost'), int(os.environ.get('MQTT_PORT', 1883)))
        return c
    
    def publish(self, batch: list[MetricData]):
        self._client.loop_start()
        payload = json.dumps([{ 'name': m.name, 'value': m.value, 'ts': m.timestamp } for m in batch])
        self._client.publish('factory/cmp01/cmp01_unit', payload)