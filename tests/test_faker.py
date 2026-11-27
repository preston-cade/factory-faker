'''FactoryFaker orchestration: config building, clock advancement, publish dispatch.'''
from factory_faker.faker import FactoryFaker

class Recorder:
    '''Stub publisher that records every batch it receives.'''
    def __init__(self):
        self.batches = []

    def publish(self, batch):
        self.batches.append(batch)

MACHINES_CFG = [
    {'name': 'cmp01', 'devices': [
        {'name': 'cmp01_unit', 'sensors': [
            {'type': 'temperature', 'name': 'oil_temp', 'unit': '°C',
             'params': {'start': 20.0, 'target': 75.0, 'k': 0.5}},
        ]},
    ]},
]

def _make(recorder=None, tick=1.0):
    rec = recorder or Recorder()
    faker = FactoryFaker.from_config(MACHINES_CFG, rec, tick_seconds=tick)
    return faker, rec

def test_from_config_builds_correct_hierarchy():
    faker, _ = _make()
    m = faker.machines[0]
    assert m.name == 'cmp01'
    assert m.devices[0].name == 'cmp01_unit'
    assert m.devices[0].sensors[0].name == 'oil_temp'

def test_tick_advances_clock_and_publishes_one_batch():
    faker, rec = _make()
    faker.tick()
    assert faker.t == 1.0
    assert len(rec.batches) == 1
    assert rec.batches[0][0].name == 'oil_temp'
    assert rec.batches[0][0].timestamp == 1.0

def test_three_ticks_three_batches_in_order():
    faker, rec = _make()
    for _ in range(3):
        faker.tick()
    assert len(rec.batches) == 3
    stamps = [b[0].timestamp for b in rec.batches]
    assert stamps == [1.0, 2.0, 3.0]       # clock monotonically advances
    values = [b[0].value for b in rec.batches]
    assert values[0] < values[-1]          # lag physics visibly ramping

def test_tick_order_uses_machine_then_device_iteration():
    cfg = [
        {'name': 'cmp01', 'devices': [
            {'name': 'cmp01_unit', 'sensors': [
                {'type': 'temperature', 'name': 'oil_temp', 'unit': '°C',
                 'params': {'start': 0, 'target': 10, 'k': 0.5}}]}]},
        {'name': 'wt01', 'devices': [
            {'name': 'wt01_unit', 'sensors': [
                {'type': 'temperature', 'name': 'water_temp', 'unit': '°C',
                 'params': {'start': 0, 'target': 10, 'k': 0.5}}]}]},
    ]
    faker, rec = FactoryFaker.from_config(cfg, Recorder(), tick_seconds=1.0), Recorder()
    faker = FactoryFaker.from_config(cfg, rec, tick_seconds=1.0)
    faker.tick()
    names = [m.name for m in rec.batches[0]]
    assert names == ['oil_temp', 'water_temp']

def test_publisher_receives_only_batches_not_machines():
    '''The publisher contract: receives MetricData lists, nothing structural.'''
    faker, rec = _make()
    faker.tick()
    assert all(isinstance(m.timestamp, float) for m in rec.batches[0])