'''Devices: config-built sensor containers.  Domain object - no pysparkplug here.'''
from .metrics import MetricData
from .sensors import Sensor, SENSOR_REGISTRY

class SensorSpec:
    '''Minimal spec resolving to a sensor via teh registry (will formalize in config.py or something later).'''

    def __init__(self, type: str, name: str, unit: str, params: dict | None = None):
        self.type = type
        self.name = name
        self.unit = unit
        self.params = params or {}

class Device:
    '''A named container of sensors that samples as a batch.  Generic by design.'''
    
    def __init__(self, name: str, sensor_specs: list[SensorSpec]):
        self.name = name
        self.sensors: list[Sensor] = []
        for spec in sensor_specs:
            try:
                sensor_cls = SENSOR_REGISTRY[spec.type]
            except KeyError:
                raise KeyError(
                    f"device '{name}': unknown sensor type '{spec.type}' (known: {sorted(SENSOR_REGISTRY)})"
                ) from None
            self.sensors.append(
                sensor_cls(name=spec.name, unit=spec.unit, **spec.params)
            )
        self._validate()
    
    def _validate(self) -> None:
        names = [s.name for s in self.sensors]
        dupes = {n for n in names if names.count(n) > 1}
        if dupes:
            raise ValueError(f"devicxe '{self.name}': duplicate sensor names {sorted(dupes)}")
    
    def sample(self, t: float) -> list[MetricData]:
        return [MetricData(name=s.name, value=s.sample(t), timestamp=t) for s in self.sensors]