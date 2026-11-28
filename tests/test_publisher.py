'''tests/test_publisher.py — PahoJsonPublisher behavior, env wiring, and failure modes.'''
import json
import pytest
from factory_faker.publisher import PahoJsonPublisher
from factory_faker.metrics import MetricData

class FakeClient:
    '''Records every publish; stands in for paho's Client.'''
    def __init__(self, connect_result=0):
        self.connect_result = connect_result
        self.creds = None
        self.connected_to = None
        self.published = []          # list of (topic, payload_str)

    def username_pw_set(self, user, pw):
        self.creds = (user, pw)

    def connect(self, host, port):
        self.connected_to = (host, port)
        return self.connect_result

    def publish(self, topic, payload):
        self.published.append((topic, payload))

    def loop_start(self): pass
    def loop_stop(self): pass


BATCH = {
    'cmp01': {
        'cmp01_unit': [
            MetricData(name='oil_temp', value=42.5, timestamp=7.0),
            MetricData(name='water_temp', value=18.2, timestamp=7.0),
        ],
        'cmp01_tank': [
            MetricData(name='tank_water_temp', value=33.1, timestamp=7.0),
        ],
    },
}

def test_publish_derives_topic_per_device():
    pc = PahoJsonPublisher(client=FakeClient())
    pc.publish(BATCH)
    client = pc._client
    assert [t for (t, _) in client.published] == [
        'factory/cmp01/cmp01_unit',
        'factory/cmp01/cmp01_tank',
    ]

def test_payload_round_trips_as_json_records():
    pc = PahoJsonPublisher(client=FakeClient())
    pc.publish(BATCH)
    (_, payload_str), = pc._client.published[:1]  # first device's payload
    records = json.loads(payload_str)
    assert records == [
        {'name': 'oil_temp', 'value': 42.5, 'ts': 7.0},
        {'name': 'water_temp', 'value': 18.2, 'ts': 7.0},
    ]

def test_one_publish_call_per_device():
    pc = PahoJsonPublisher(client=FakeClient())
    pc.publish(BATCH)
    assert len(pc._client.published) == 2   # 2 devices, not 2 metrics

def test_env_vars_wire_into_client(monkeypatch):
    monkeypatch.setenv('MQTT_HOST', 'broker.local')
    monkeypatch.setenv('MQTT_PORT', '1884')
    monkeypatch.setenv('MQTT_USER', 'testuser')
    monkeypatch.setenv('MQTT_PASS', 'testpass')
    fake = FakeClient()
    print(fake)
    PahoJsonPublisher(client=fake)          # or wherever _build_client is invoked
    assert fake.connected_to == ('broker.local', 1884)
    assert fake.creds == ('testuser', 'testpass')

def test_missing_env_defaults_to_localhost(monkeypatch):
    for var in ('MQTT_HOST', 'MQTT_PORT', 'MQTT_USER', 'MQTT_PASS'):
        monkeypatch.delenv(var, raising=False)
    fake = FakeClient()
    PahoJsonPublisher(client=fake)
    assert fake.connected_to == ('localhost', 1883)

def test_failed_connect_raises_loudly():
    fake = FakeClient(connect_result=1)
    with pytest.raises(Exception):          # tighten to your actual exception type
        PahoJsonPublisher(client=fake)