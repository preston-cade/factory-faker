'''
Sensor classes: value generators for simulated industrial telemetry.

Each Sensor subclass implements one kind of measurement (temperature,
pressure, state) and its physics. Sensors produce Scalar values on a
clock; they know nothing about MQTT, Sparkplug, or Ignition — publishing
lives in publisher.py (see README: Architecture).
'''

from abc import ABC, abstractmethod
import random

Scalar = bool | int | float | str

class Sensor(ABC):
    DATATYPE: type # float, int, bool, str
    def __init__(self, name: str, unit: str):
        self.name = name
        self.unit = unit
    
    @abstractmethod
    def sample(self, t: float) -> Scalar:
        'Return this sensor\'s value at time t' 
        ...

class TemperatureSensor(Sensor):
    DATATYPE = float

    def __init__(self, name: str, unit: str, start: float, target: float, k: float = 0.1, noise: float = 0.0):
        super().__init__(name, unit)
        self._value = start
        self.target = target
        self.k = k
        self.noise = noise

    def sample(self, t: float) -> float:
        self._value += self.k * (self.target - self._value)
        self._value += random.uniform(-self.noise, self.noise)
        return self._value

SENSOR_REGISTRY: dict[str, type[Sensor]] = {
    "temperature": TemperatureSensor
}