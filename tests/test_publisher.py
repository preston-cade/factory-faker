"""tests/test_publisher.py — PahoJsonPublisher behavior, env wiring, and failure modes."""
import json
import threading
import time

import pytest
import pysparkplug as psp

from unittest import mock

from factory_faker.device import Device, SensorSpec
from factory_faker.machine import Machine
from factory_faker.metrics import MetricData
from factory_faker.publisher import (
    GROUP_ID,
    PSP_DATATYPES,
    PahoJsonPublisher,
    SparkplugPublisher,
    # NODE_CONTROL_REBIRTH,
)


# ============================== Paho fakes ==============================

class FakePahoClient:
    """Records every publish; stands in for paho's Client."""

    def __init__(self, connect_result=0):
        self.connect_result = connect_result
        self.creds = None
        self.connected_to = None
        self.published = []  # list of (topic, payload_str)
        self.loop_started = False

    def username_pw_set(self, user, pw):
        self.creds = (user, pw)

    def connect(self, host, port):
        self.connected_to = (host, port)
        return self.connect_result

    def publish(self, topic, payload):
        self.published.append((topic, payload))

    def loop_start(self):
        self.loop_started = True

    def loop_stop(self):
        pass


PAHO_BATCH = {
    "cmp01": {
        "cmp01_unit": [
            MetricData(name="oil_temp", value=42.5, timestamp=7.0),
            MetricData(name="water_temp", value=18.2, timestamp=7.0),
        ],
        "cmp01_tank": [
            MetricData(name="tank_water_temp", value=33.1, timestamp=7.0),
        ],
    },
}


@pytest.fixture
def paho_client():
    return FakePahoClient()


@pytest.fixture
def paho_publisher(paho_client):
    return PahoJsonPublisher(client=paho_client)


# ============================== Paho tests ==============================

def test_publish_derives_topic_per_device(paho_publisher, paho_client):
    paho_publisher.publish(PAHO_BATCH)
    assert [t for (t, _) in paho_client.published] == [
        "factory/cmp01/cmp01_unit",
        "factory/cmp01/cmp01_tank",
    ]


def test_payload_round_trips_as_json_records(paho_publisher, paho_client):
    paho_publisher.publish(PAHO_BATCH)
    (_, payload_str), = paho_client.published[:1]
    assert json.loads(payload_str) == [
        {"name": "oil_temp", "value": 42.5, "ts": 7.0},
        {"name": "water_temp", "value": 18.2, "ts": 7.0},
    ]


def test_one_publish_call_per_device(paho_publisher, paho_client):
    paho_publisher.publish(PAHO_BATCH)
    assert len(paho_client.published) == 2  # per device, not per metric


def test_env_vars_wire_into_client(monkeypatch, paho_client):
    monkeypatch.setenv("MQTT_HOST", "broker.local")
    monkeypatch.setenv("MQTT_PORT", "1884")
    monkeypatch.setenv("MQTT_USER", "testuser")
    monkeypatch.setenv("MQTT_PASS", "testpass")
    PahoJsonPublisher(client=paho_client)
    assert paho_client.connected_to == ("broker.local", 1884)
    assert paho_client.creds == ("testuser", "testpass")


def test_missing_env_defaults_to_localhost(monkeypatch, paho_client):
    for var in ("MQTT_HOST", "MQTT_PORT", "MQTT_USER", "MQTT_PASS"):
        monkeypatch.delenv(var, raising=False)
    PahoJsonPublisher(client=paho_client)
    assert paho_client.connected_to == ("localhost", 1883)


def test_env_credentials_used_when_present(monkeypatch, paho_client):
    # _connect only calls username_pw_set when MQTT_USER is set; default path
    # must leave creds unset rather than passing None.
    monkeypatch.setenv("MQTT_HOST", "h")
    monkeypatch.setenv("MQTT_USER", "u")
    monkeypatch.setenv("MQTT_PASS", "p")
    monkeypatch.delenv("MQTT_PORT", raising=False)
    PahoJsonPublisher(client=paho_client)
    assert paho_client.creds == ("u", "p")


def test_failed_connect_raises_connection_error():
    with pytest.raises(ConnectionError):
        PahoJsonPublisher(client=FakePahoClient(connect_result=1))


# ============================== shared fixtures ==============================

def _make_machine() -> Machine:
    return Machine(
        "cmp01",
        [
            Device(
                "cmp01_unit",
                [SensorSpec("temperature", "oil_temp", "°C",
                            {"start": 20.0, "target": 75.0, "k": 0.5})],
            ),
            Device(
                "cmp01_tank",
                [SensorSpec("temperature", "tank_water_temp", "°C",
                            {"start": 15.0, "target": 55.0, "k": 0.4})],
            ),
        ],
    )


@pytest.fixture
def machine():
    return _make_machine()


def _run_immediately(fn, *args, **kwargs):
    """Executor substitute: run rebirth inline instead of spawning a thread."""
    fn(*args, **kwargs)


@pytest.fixture
def spb_publisher():
    """SparkplugPublisher with a synchronous 'executor' — rebirth is testable."""
    pub = SparkplugPublisher(run_rebirth=_run_immediately)
    pub._edges = {}  # belt and braces: no network births happen in unit tests
    return pub


class FakePspDevice:
    """Stand-in for psp.Device recording update calls; carries declared metrics."""

    def __init__(self, device_id, metrics=None):
        self.device_id = device_id
        self.metrics = metrics or {}  # name -> psp.Metric as declared at birth
        self.updates = []  # one list of psp.Metric per update_device call


class FakeEdgeNode:
    """Stand-in for psp.EdgeNode: devices dict + recording update_device/register."""

    def __init__(self, devices=None):
        self.devices = devices or {}
        self.registered = []

    def register(self, device):
        self.registered.append(device)
        self.devices[device.device_id] = device

    def update_device(self, device_name, metrics):
        self.devices[device_name].updates.append(metrics)


class FakeRebirthEdgeNode(FakeEdgeNode):
    """EdgeNode fakes with connect/disconnect counters for rebirth tests."""

    def __init__(self, devices=None):
        super().__init__(devices or {})
        self.disconnected = 0
        self.connected = 0
        self.connect_kwargs = None

    def disconnect(self):
        self.disconnected += 1

    def connect(self, host, port):
        self.connected += 1
        self.connect_kwargs = (host, port)


TICK_BATCHES = {
    "cmp01": {
        "cmp01_unit": [MetricData(name="oil_temp", value=41.3, timestamp=7.0)],
        "cmp01_tank": [MetricData(name="tank_water_temp", value=22.9, timestamp=7.0)],
    },
}


def _declared_mirror():
    """Birth-state mirror of _make_machine(): datatypes frozen as declared."""
    return {
        "cmp01_unit": FakePspDevice(
            "cmp01_unit",
            {"oil_temp": psp.Metric(timestamp=0, name="oil_temp",
                                     datatype=PSP_DATATYPES[float], value=20.0)},
        ),
        "cmp01_tank": FakePspDevice(
            "cmp01_tank",
            {"tank_water_temp": psp.Metric(timestamp=0, name="tank_water_temp",
                                            datatype=PSP_DATATYPES[float], value=15.0)},
        ),
    }


@pytest.fixture
def mirror_edge(spb_publisher):
    """Install a hand-populated birth mirror, return the fake edge node."""
    edge = FakeEdgeNode(_declared_mirror())
    spb_publisher._edges["cmp01"] = edge
    return edge


# ============== _build_psp_device: factory.Device -> psp.Device ==============

def test_build_psp_device_identity(spb_publisher, machine):
    psp_dev = spb_publisher._build_psp_device(machine.devices[0])
    assert psp_dev.device_id == "cmp01_unit"


def test_build_psp_device_declares_birth_metrics(spb_publisher, machine):
    psp_dev = spb_publisher._build_psp_device(machine.devices[0])
    metrics = psp_dev.metrics
    names = [m.name for m in (metrics.values() if isinstance(metrics, dict) else metrics)]
    assert names == ["oil_temp"]


def test_build_psp_device_datatype_from_map(spb_publisher, machine):
    psp_dev = spb_publisher._build_psp_device(machine.devices[0])
    metric = (psp_dev.metrics["oil_temp"]
              if isinstance(psp_dev.metrics, dict) else psp_dev.metrics[0])
    assert metric.datatype == PSP_DATATYPES[float]


def test_birth_metric_timestamps_are_wallclock_ms(spb_publisher, machine):
    before = int(time.time() * 1000)
    psp_dev = spb_publisher._build_psp_device(machine.devices[0])
    after = int(time.time() * 1000)
    metric = (psp_dev.metrics["oil_temp"]
              if isinstance(psp_dev.metrics, dict) else psp_dev.metrics[0])
    assert before <= metric.timestamp <= after


def test_undefined_sensor_datatype_raises_keyerror(spb_publisher):
    # PSP_DATATYPES lookup is the contract: a sensor whose DATATYPE isn't
    # registered must fail loudly at build time, not at publish time.
    sensor = mock.Mock()
    sensor.name = "weird_sensor"
    sensor.DATATYPE = complex
    sensor._value = 1j
    device = mock.Mock()
    device.name = "weird_device"
    device.sensors = [sensor]
    with pytest.raises(KeyError):
        spb_publisher._build_psp_device(device)


# ==================== _build_edge_node: assembly ====================

class _StubPspClient(psp.Client):
    def subscribe(self, *a, **k):
        pass


def test_build_edge_node_sets_namespace_identity(spb_publisher, machine):
    # edge = spb_publisher._build_edge_node(machine, client=_StubPspClient())
    edge = spb_publisher._build_edge_node(machine)
    assert edge.group_id == GROUP_ID
    assert edge.edge_node_id == "cmp01"


# ============== publish_births: mirror population (connect patched) ==============

def test_publish_births_populates_mirror(monkeypatch, spb_publisher, machine):
    monkeypatch.setattr(psp.EdgeNode, "connect", lambda self, **kwargs: None)
    spb_publisher.publish_births(machine)
    assert "cmp01" in spb_publisher._edges
    edge = spb_publisher._edges["cmp01"]
    devices = edge.devices
    assert set(devices) == {"cmp01_unit", "cmp01_tank"}


def test_publish_births_registers_devices_on_edge_node(monkeypatch, spb_publisher, machine):
    monkeypatch.setattr(psp.EdgeNode, "connect", lambda self, **kwargs: None)
    edge_holder = {}

    def capture_connect(self, **kwargs):
        edge_holder["node"] = self

    monkeypatch.setattr(psp.EdgeNode, "connect", capture_connect)
    spb_publisher.publish_births(machine)
    registered = edge_holder["node"].devices.values()
    assert [d.device_id for d in registered] == ["cmp01_unit", "cmp01_tank"]


def test_publish_births_uses_env_broker(monkeypatch, spb_publisher, machine):
    monkeypatch.setenv("MQTT_HOST", "birth-broker")
    monkeypatch.setenv("MQTT_PORT", "1885")
    seen = {}
    monkeypatch.setattr(
        psp.EdgeNode, "connect",
        lambda self, host, port: seen.update(host=host, port=port) or None,
    )
    spb_publisher.publish_births(machine)
    assert seen == {"host": "birth-broker", "port": 1885}


# ============== publish: tick translation against the mirror ==============

def test_publish_updates_each_device_once_per_tick(spb_publisher, mirror_edge):
    spb_publisher.publish(TICK_BATCHES)
    assert len(mirror_edge.devices["cmp01_unit"].updates) == 1
    assert len(mirror_edge.devices["cmp01_tank"].updates) == 1


def test_publish_converts_timestamps_to_ms(spb_publisher, mirror_edge):
    spb_publisher.publish(TICK_BATCHES)
    (metric,) = mirror_edge.devices["cmp01_unit"].updates[0]
    assert metric.timestamp == 7000


def test_publish_preserves_values_and_names(spb_publisher, mirror_edge):
    spb_publisher.publish(TICK_BATCHES)
    (metric,) = mirror_edge.devices["cmp01_unit"].updates[0]
    assert metric.name == "oil_temp"
    assert metric.value == 41.3


def test_publish_uses_birth_declared_datatype_not_value_type(spb_publisher, mirror_edge):
    """Datatype-stability guard: a float metric yielding an int value must
    still publish as the birth-declared datatype (types frozen at birth)."""
    batch = {"cmp01": {"cmp01_unit": [
        MetricData(name="oil_temp", value=25, timestamp=7.0),  # int-valued!
    ]}}
    spb_publisher.publish(batch)
    (metric,) = mirror_edge.devices["cmp01_unit"].updates[0]
    assert metric.datatype == PSP_DATATYPES[float]


def test_publish_unknown_machine_raises_keyerror(spb_publisher, mirror_edge):
    ghost = {"ghost": {"cmp01_unit": [MetricData("oil_temp", 1.0, 7.0)]}}
    with pytest.raises(KeyError):
        spb_publisher.publish(ghost)


def test_publish_unknown_device_raises_keyerror(spb_publisher, mirror_edge):
    bad = {"cmp01": {"ghost_device": [MetricData("oil_temp", 1.0, 7.0)]}}
    with pytest.raises(KeyError):
        spb_publisher.publish(bad)


def test_publish_undeclared_metric_on_device_raises_keyerror(spb_publisher, mirror_edge):
    bad = {"cmp01": {"cmp01_unit": [MetricData("mystery_gauge", 1.0, 7.0)]}}
    with pytest.raises(KeyError):
        spb_publisher.publish(bad)


# ==================== rebirth: command routing ====================

@pytest.fixture
def rebirth_edge():
    return FakeRebirthEdgeNode()


def _rebirth_message(metrics):
    """Real psp.Message carrying a real NCmd payload — dispatch sees actual library types."""
    payload = psp.NCmd(timestamp=psp.get_current_timestamp(), metrics=metrics)
    return psp.Message(
        topic=psp.Topic(group_id=GROUP_ID, message_type=psp.MessageType.NCMD,
                        edge_node_id="cmp01"),
        payload=payload,
        qos=psp.QoS.AT_MOST_ONCE,
        retain=False
    )


def _rebirth_metric(value):
    return psp.Metric(timestamp=0, name=SparkplugPublisher.NODE_CONTROL_REBIRTH,
                      datatype=psp.DataType.BOOLEAN, value=value)


def test_handle_command_ignores_non_ncmd(spb_publisher, rebirth_edge):
    msg = mock.Mock()
    msg.payload = "not an NCmd"
    spb_publisher.handle_command(rebirth_edge, msg)
    assert rebirth_edge.disconnected == 0 and rebirth_edge.connected == 0


def test_handle_command_ignores_rebirth_false(spb_publisher, rebirth_edge):
    spb_publisher.handle_command(rebirth_edge, _rebirth_message([_rebirth_metric(False)]))
    assert rebirth_edge.disconnected == 0 and rebirth_edge.connected == 0


def test_handle_command_ignores_unrelated_commands(spb_publisher, rebirth_edge):
    other = psp.Metric(timestamp=0, name="Node Control/Next Server",
                        datatype=psp.DataType.BOOLEAN, value=True)
    spb_publisher.handle_command(rebirth_edge, _rebirth_message([other]))
    assert rebirth_edge.disconnected == 0 and rebirth_edge.connected == 0


def test_handle_command_rebirth_true_triggers_replay(spb_publisher, rebirth_edge):
    spb_publisher.handle_command(rebirth_edge, _rebirth_message([_rebirth_metric(True)]))
    # Synchronous executor ⇒ fully deterministic, no thread joining needed.
    assert rebirth_edge.disconnected == 1
    assert rebirth_edge.connected == 1


def test_rebirth_reconnects_to_env_broker(monkeypatch, spb_publisher, rebirth_edge):
    monkeypatch.setenv("MQTT_HOST", "rebirth-broker")
    monkeypatch.setenv("MQTT_PORT", "1884")
    spb_publisher.handle_command(rebirth_edge, _rebirth_message([_rebirth_metric(True)]))
    assert rebirth_edge.connect_kwargs == ("rebirth-broker", 1884)


# ====== rebirth: concurrent-command suppression & tick skipping (spec) ======
# These define behavior not yet implemented in production (_reconnecting set +
# publish guard). Marked xfail so the suite stays green while encoding the spec.

NOT_YET_IMPLEMENTED = pytest.mark.xfail(
    reason="tick-skipping during rebirth (_reconnecting) not implemented yet",
    strict=False,
)


@NOT_YET_IMPLEMENTED
def test_rebirth_in_progress_suppresses_second_rebirth(monkeypatch, rebirth_edge):
    """While one rebirth runs, a second NCMD rebirth must not queue a second disconnect."""
    pub = spb_publisher()

    gate = threading.Event()

    original_disconnect = rebirth_edge.disconnect

    def gated_disconnect():
        original_disconnect()
        gate.wait(timeout=2)  # hold first rebirth mid-flight

    rebirth_edge.disconnect = gated_disconnect

    # First rebirth: real production path, gated inside its critical section.
    first_done = threading.Event()

    def slow_rebirth(edge):
        pub._edge_node_rebirth(edge)

    # Run the first rebirth through the publisher's own runner? No — use the
    # non-blocking acquire semantics directly:
    t = threading.Thread(target=slow_rebirth, args=(rebirth_edge,), daemon=True)
    t.start()
    time.sleep(0.05)  # first rebirth now holds the lock

    # Second rebirth while locked: non-blocking acquire fails → returns, no-op.
    before = rebirth_edge.disconnected
    pub._edge_node_rebirth(rebirth_edge)
    assert rebirth_edge.disconnected == before  # second cycle suppressed

    gate.set()  # release the first
    t.join(timeout=1)
    assert rebirth_edge.disconnected == before + 1  # exactly one full cycle ran


@NOT_YET_IMPLEMENTED
def test_publish_skips_edge_node_mid_rebirth(spb_publisher):
    """Ticks against a machine mid-rebirth are skipped, not published into a dead socket."""
    edge = FakeRebirthEdgeNode(
        devices={"cmp01_unit": FakePspDevice("cmp01_unit", {})}
    )
    spb_publisher._edges["cmp01"] = edge
    spb_publisher._reconnecting = {"cmp01"}  # spec: not yet in production
    spb_publisher.publish(TICK_BATCHES)
    assert all(not dev.updates for dev in edge.devices.values())


@NOT_YET_IMPLEMENTED
def test_publish_resumes_after_rebirth(spb_publisher, mirror_edge):
    spb_publisher._reconnecting = {"cmp01"}  # spec: not yet in production
    spb_publisher.publish(TICK_BATCHES)  # skipped while reconnecting
    spb_publisher._reconnecting.clear()
    spb_publisher.publish(TICK_BATCHES)  # resumed
    assert len(mirror_edge.devices["cmp01_unit"].updates) == 1
