'''Machine assembly, validation, and cross-device batch flattening.'''
from factory_faker.device import Device, SensorSpec
from factory_faker.machine import Machine

def _make_device(name: str, sensor_name: str = 'oil_temp') -> Device:
    return Device(name, [
        SensorSpec('temperature', sensor_name, '°C',
                   {'start': 20.0, 'target': 50.0, 'k': 0.5}),
    ])

def test_machine_flattens_all_device_batches():
    m = Machine('cmp01', [
        _make_device('cmp01_unit', 'oil_temp'),
        _make_device('cmp01_tank', 'tank_water_temp'),
    ])
    batch = m.sample(0.0)
    assert len(batch) == 2
    assert [metric.name for metric in batch] == ['oil_temp', 'tank_water_temp']

def test_sample_returns_metricdata_with_stamp():
    m = Machine('cmp01', [_make_device('cmp01_unit')])
    (metric,) = m.sample(1.5)
    assert metric.timestamp == 1.5     # faker's clock value flows through unchanged

def test_duplicate_device_names_rejected():
    try:
        Machine('cmp01', [_make_device('dupe'), _make_device('dupe')])
        assert False, 'expected ValueError'
    except ValueError:
        pass

def test_empty_machine_allowed():
    m = Machine('cmp01', [])
    assert m.sample(0.0) == []   # degenerate but coherent — decision, worth encoding