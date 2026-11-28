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

def _make(tick=1.0, cfg=MACHINES_CFG):
    rec = Recorder()
    faker = FactoryFaker.from_config(cfg, rec, tick_seconds=tick)
    return faker, rec

def test_from_config_builds_correct_hierarchy():
    faker, _ = _make()
    m = faker.machines[0]
    assert m.name == 'cmp01'
    assert m.devices[0].name == 'cmp01_unit'
    assert m.devices[0].sensors[0].name == 'oil_temp'

def test_tick_advances_clock_and_publishes_nested_batch():
    faker, rec = _make()
    faker.tick()
    assert faker.t == 1.0
    assert len(rec.batches) == 1
    batch = rec.batches[0]                      # dict[str, dict[str, list[MetricData]]]
    assert batch['cmp01']['cmp01_unit'][0].name == 'oil_temp'
    assert batch['cmp01']['cmp01_unit'][0].timestamp == 1.0

def test_three_ticks_three_batches_in_order():
    faker, rec = _make()
    for _ in range(3):
        faker.tick()
    assert len(rec.batches) == 3
    stamps = [rec.batches[i]['cmp01']['cmp01_unit'][0].timestamp for i in range(3)]
    assert stamps == [1.0, 2.0, 3.0]            # clock monotonically advances
    values = [rec.batches[i]['cmp01']['cmp01_unit'][0].value for i in range(3)]
    assert values[0] < values[-1]               # lag physics visibly ramping

def test_tick_preserves_machine_then_device_iteration():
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
    faker, rec = _make(cfg=cfg)
    faker.tick()
    assert list(rec.batches[0].keys()) == ['cmp01', 'wt01']        # machine order
    assert list(rec.batches[0]['cmp01'].keys()) == ['cmp01_unit']  # device order

def test_publisher_receives_only_batches_not_machines():
    '''Contract shape: nested metric dicts, no structural objects.'''
    faker, rec = _make()
    faker.tick()
    metrics = rec.batches[0]['cmp01']['cmp01_unit']
    assert all(isinstance(m.timestamp, float) for m in metrics)
    assert all(isinstance(m.name, str) for m in metrics)

def test_multi_device_single_machine_nesting():
    '''Both starter devices land as separate entries under one machine.'''
    cfg = [
        {'name': 'cmp01', 'devices': [
            {'name': 'cmp01_unit', 'sensors': [
                {'type': 'temperature', 'name': 'oil_temp', 'unit': '°C',
                 'params': {'start': 0, 'target': 10, 'k': 0.5}}]},
            {'name': 'cmp01_tank', 'sensors': [
                {'type': 'temperature', 'name': 'tank_water_temp', 'unit': '°C',
                 'params': {'start': 0, 'target': 10, 'k': 0.5}}]}]},
    ]
    faker, rec = _make(cfg=cfg)
    faker.tick()
    assert sorted(rec.batches[0]['cmp01'].keys()) == ['cmp01_tank', 'cmp01_unit']