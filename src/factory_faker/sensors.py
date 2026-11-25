'''
Sensor classes: value generators for simulated industrial telemetry.

Each Sensor subclass implements one kind of measurement (temperature,
pressure, state) and its physics. Sensors produce Scalar values on a
clock; they know nothing about MQTT, Sparkplug, or Ignition — publishing
lives in publisher.py (see README: Architecture).
'''

import pysparkplug as psp
from abc import ABC, abstractmethod

Scalar = bool | int | float | str

class Sensor(ABC):
    DATATYPE: psp.DataType
    def __init__(self, name: str, unit: str):
        self.name = name
        self.unit = unit
    
    @abstractmethod
    'Return this sensor\'s value at time t'
    def sample(self, t: float) -> Scalar:
        ...

class TemperatureSensor(Sensor):
    DATATYPE = psp.DataType.Float64

    def sample(self, t: float) -> float:
        return 0.0 # TODO: make return something other than freezing