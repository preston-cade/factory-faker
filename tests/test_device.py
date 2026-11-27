'''Device assembly and batch-sampling behavior.'''
from factory_faker.device import Device, SensorSpec

def test_device_samples_as_batch():
    d = Device('cmp01_unit', [
        SensorSpec('temperature', 'oil_temp', '°C', {'start': 20.0, 'target': 75.0, 'k': 0.08}),
        SensorSpec('temperature', 'water_temp', '°C', {'start': 18.0, 'target': 60.0, 'k': 0.05}),
    ])
    batch = d.sample(0.0)
    assert len(batch) == 2
    assert [m.name for m in batch] == ['oil_temp', 'water_temp']

def test_temperature_ramps_toward_target():
    d = Device('cmp01_unit', [
        SensorSpec('temperature', 'oil_temp', '°C', {'start': 20.0, 'target': 75.0, 'k': 0.5}),
    ])
    first = d.sample(0.0)[0].value
    last = d.sample(10.0)[0].value
    assert last > first          # lag physics moves toward target
    assert last < 75.0           # hasn't overshot after two samples

def test_duplicate_sensor_names_rejected():
    specs = [SensorSpec('temperature', 'oil_temp', '°C', {'start': 0, 'target': 0}),
             SensorSpec('temperature', 'oil_temp', '°C', {'start': 0, 'target': 0})]
    try:
        Device('bad_dev', specs)
        assert False, 'expected ValueError'
    except ValueError:
        pass

def test_unknown_sensor_type_keyerror():
    specs = [SensorSpec('thermocoupler', 'oil_temp', '°C')]
    try:
        Device('bad_dev', specs)
        assert False, 'expected KeyError'
    except KeyError:
        pass