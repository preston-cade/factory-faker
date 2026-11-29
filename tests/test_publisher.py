'''tests/test_publisher.py — PahoJsonPublisher behavior, env wiring, and failure modes.'''
import json
import time
import pytest
import pysparkplug as psp
from factory_faker.publisher import (
    SparkplugPublisher,
    PahoJsonPublisher,
    PSP_DATATYPES,
    GROUP_ID,
)
from factory_faker.device import Device, SensorSpec
from factory_faker.machine import Machine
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

# ---------- fixtures & helpers ----------

def _make_machine() -> Machine:
    return Machine("cmp01", [
        Device("cmp01_unit", [
            SensorSpec("temperature", "oil_temp", "°C",
                       {"start": 20.0, "target": 75.0, "k": 0.5}),
        ]),
        Device("cmp01_tank", [
            SensorSpec("temperature", "tank_water_temp", "°C",
                       {"start": 15.0, "target": 55.0, "k": 0.4}),
        ]),
    ])


def _make_publisher_no_client() -> SparkplugPublisher:
    """SparkplugPublisher whose _build_client never runs (no client, no network).

    Requires the production code to tolerate client=None *at construction*
    (build deferred). If construction insists on building a client, adjust
    production to `self._client = client` when None and build lazily at births —
    that laziness is desirable anyway (host tests never construct network objects).
    """
    return SparkplugPublisher()


class FakePspDevice:
    """Stand-in for a psp.Device recording update calls; carries declared metrics."""
    def __init__(self, device_id: str, metrics: dict[str, "psp.Metric"]):
        self.device_id = device_id
        self.metrics = metrics          # name -> psp.Metric (with .datatype as declared at birth)
        self.updates = []               # list[list[psp.Metric]] — one entry per update_device call


class FakeEdgeNode:
    """Stand-in for a psp.EdgeNode: devices dict + recording update_device."""
    def __init__(self, devices: dict[str, FakePspDevice]):
        self.devices = devices
        self.registered = []

    def register(self, device):
        self.registered.append(device)
        self.devices[device.device_id] = device

    def update_device(self, device_name, metrics):
        self.devices[device_name].updates.append(metrics)

class StubClient(psp.Client):
    def subscribe(self, *a, **k):
        pass


def _install_mirror(pub: SparkplugPublisher, machine_name: str = "cmp01") -> FakeEdgeNode:
    """Hand-populate pub._edges with a fake edge node mirroring the birth state."""
    declared = {
        "cmp01_unit": FakePspDevice("cmp01_unit", {
            "oil_temp": psp.Metric(timestamp=0, name="oil_temp",
                                   datatype=PSP_DATATYPES[float], value=20.0),
        }),
        "cmp01_tank": FakePspDevice("cmp01_tank", {
            "tank_water_temp": psp.Metric(timestamp=0, name="tank_water_temp",
                                           datatype=PSP_DATATYPES[float], value=15.0),
        }),
    }
    edge = FakeEdgeNode(dict(declared))
    pub._edges[machine_name] = edge
    return edge


TICK_BATCHES = {
    "cmp01": {
        "cmp01_unit": [
            MetricData(name="oil_temp", value=41.3, timestamp=7.0),
        ],
        "cmp01_tank": [
            MetricData(name="tank_water_temp", value=22.9, timestamp=7.0),
        ],
    },
}


# ---------- _build_psp_device: translation ----------

def test_build_psp_device_identity():
    pub = _make_publisher_no_client()
    machine = _make_machine()
    psp_dev = pub._build_psp_device(machine.devices[0])
    assert psp_dev.device_id == "cmp01_unit"


def test_build_psp_device_declares_birth_metrics():
    pub = _make_publisher_no_client()
    machine = _make_machine()
    psp_dev = pub._build_psp_device(machine.devices[0])
    metrics = psp_dev.metrics                 # adapt accessor if library returns differently
    assert [m.name for m in (metrics.values() if isinstance(metrics, dict) else metrics)] == ["oil_temp"]


def test_build_psp_device_datatype_from_map():
    pub = _make_publisher_no_client()
    machine = _make_machine()
    psp_dev = pub._build_psp_device(machine.devices[0])
    m = psp_dev.metrics["oil_temp"] if isinstance(psp_dev.metrics, dict) else psp_dev.metrics[0]
    assert m.datatype == PSP_DATATYPES[float]


def test_birth_metric_timestamps_are_wallclock_ms():
    pub = _make_publisher_no_client()
    machine = _make_machine()
    before = int(time.time() * 1000)
    psp_dev = pub._build_psp_device(machine.devices[0])
    after = int(time.time() * 1000)
    m = psp_dev.metrics["oil_temp"] if isinstance(psp_dev.metrics, dict) else psp_dev.metrics[0]
    assert before <= m.timestamp <= after


# ---------- _build_edge_node: assembly ----------

def test_build_edge_node_sets_namespace_identity():
    pub = _make_publisher_no_client()
    edge = pub._build_edge_node(_make_machine(), client=StubClient())   # client type unchecked until connect
    assert edge.group_id == GROUP_ID
    assert edge.edge_node_id == "cmp01"


# ---------- publish_births: mirror population (connect patched) ----------

def test_publish_births_populates_mirror(monkeypatch):
    monkeypatch.setattr(psp.EdgeNode, "connect", lambda self, **kwargs: None)
    pub = _make_publisher_no_client()
    pub.publish_births(_make_machine())      # production passes its own _client into EdgeNode
    assert "cmp01" in pub._edges
    edge = pub._edges["cmp01"]
    # devices property returns a copy of {device_id: Device} per the API — inspect reality:
    devices = edge.devices
    assert set(devices) == {"cmp01_unit", "cmp01_tank"}
    # if that still fails, check the source for where register stores devices
    # and assert against THAT surface (or against edge_node's internal attr).


# ---------- publish: tick translation against the mirror ----------

def test_publish_updates_each_device_once_per_tick():
    pub = _make_publisher_no_client()
    edge = _install_mirror(pub)
    pub.publish(TICK_BATCHES)
    assert len(edge.devices["cmp01_unit"].updates) == 1
    assert len(edge.devices["cmp01_tank"].updates) == 1


def test_publish_converts_timestamps_to_ms():
    pub = _make_publisher_no_client()
    edge = _install_mirror(pub)
    pub.publish(TICK_BATCHES)
    (metric,) = edge.devices["cmp01_unit"].updates[0]
    assert metric.timestamp == 7000


def test_publish_preserves_values_and_names():
    pub = _make_publisher_no_client()
    edge = _install_mirror(pub)
    pub.publish(TICK_BATCHES)
    (metric,) = edge.devices["cmp01_unit"].updates[0]
    assert metric.name == "oil_temp"
    assert metric.value == 41.3


def test_publish_uses_birth_declared_datatype_not_value_type():
    """THE datatype-stability guard: a float metric yielding an int value must
    still publish as the birth-declared datatype (Sparkplug rule: types frozen at birth)."""
    pub = _make_publisher_no_client()
    edge = _install_mirror(pub)
    odd_batch = {
        "cmp01": {
            "cmp01_unit": [MetricData(name="oil_temp", value=25, timestamp=7.0)],  # int-valued!
        }
    }
    pub.publish(odd_batch)
    (metric,) = edge.devices["cmp01_unit"].updates[0]
    assert metric.datatype == PSP_DATATYPES[float]   # fails against type(m.value) implementation


def test_publish_unknown_machine_raises_keyerror():
    pub = _make_publisher_no_client()
    _install_mirror(pub)
    ghost = {"ghost": {"cmp01_unit": [MetricData("oil_temp", 1.0, 7.0)]}}
    with pytest.raises(KeyError):
        pub.publish(ghost)


def test_publish_unknown_device_raises_keyerror():
    pub = _make_publisher_no_client()
    _install_mirror(pub)
    bad = {"cmp01": {"ghost_device": [MetricData("oil_temp", 1.0, 7.0)]}}
    with pytest.raises(KeyError):
        pub.publish(bad)


def test_publish_undeclared_metric_on_device_raises_keyerror():
    """A metric never declared at birth must fail loudly, not silently appear in DDATA."""
    pub = _make_publisher_no_client()
    _install_mirror(pub)
    bad = {"cmp01": {"cmp01_unit": [MetricData("mystery_gauge", 1.0, 7.0)]}}
    with pytest.raises(KeyError):
        pub.publish({"cmp01": {"cmp01_unit": [MetricData("mystery_gauge", 1.0, 7.0)]}})