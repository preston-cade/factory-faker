'''Publisher: Send the formatted data to the MQTT broker client'''
import json, os
import paho.mqtt.client as mqtt
from .metrics import MetricData
import pysparkplug as psp

# data types from pysparkplug
PSP_DATATYPES: dict[type, psp.datatype] = {
    float: psp.DataType.Float64,
    int: psp.DataType.Int64,
    bool: psp.DataType.Boolean,
    str: psp.DataType.String
}

class PahoJsonPublisher:
    '''Debug/verification publisher: plain JSON on human-readable topics to verify connection.'''
    def __init__(self, client=None):
        self._client = client if client is not None else self._build_client()
        self._connect(self._client)

    def _connect(self, c):
        user = os.environ.get("MQTT_USER")
        pw = os.environ.get("MQTT_PASS")
        if user:
            c.username_pw_set(user, pw)
        host = os.environ.get("MQTT_HOST", "localhost")
        port = int(os.environ.get("MQTT_PORT", 1883))
        result = c.connect(host, port)
        if result != 0:
            raise ConnectionError(f"MQTT connect failed, code {result}")
        c.loop_start()
    
    def _build_client(self):
        c = mqtt.Client()
        c.username_pw_set(os.environ.get('MQTT_USER'), os.environ.get('MQTT_PASS'))
        c.connect(os.environ.get('MQTT_HOST', 'localhost'), int(os.environ.get('MQTT_PORT', 1883)))
        return c
    
    def publish(self, tick_batches: dict[str, dict[str, list[MetricData]]]) -> None:
        for machine_name, devices in tick_batches.items():
            for device_name, metrics in devices.items():
                topic = f'factory/{machine_name}/{device_name}'
                payload = json.dumps([
                    {'name': m.name, 'value': m.value, 'ts': m.timestamp}
                    for m in metrics
                ])
                self._client.publish(topic, payload)