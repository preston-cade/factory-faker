'''Metric value objects passed from generation (devices/sensors) to publication (publisher).'''
from dataclasses import dataclasses
from .sensors import Scalar

@dataclass(frozen=True)
class MetricData:
    '''One sensor reading destined for one Sparkplug metric.'''
    name: str
    value: Scalar
    timestamp: float  # seconds - sim clock, stamped by faker, not by sensors