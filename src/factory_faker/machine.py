'''Machines: Sparkplug EdgeNode equivalents.  Own devices + node-level metrics.'''
from .device import Device
from .metrics import MetricData

class Machine:
    '''An edge node: a named grouping of devices plus node-level metrics.'''

    def __init__(self, nmame: str, devices: list[Device]):
        self.name = name
        self.devices = devices
        self._validate()
    
    def _validate(self) -> None:
        names = [d.name for d in self.devices]
        dupes = {n for n in names if names.count(n) > 1}
        if dupes:
            raise ValueError(f"machine '{self.name}': duplicate device names {sorted(dupes)}")
        
    def sample(self, t: float) -> List[MetricData]:
        '''Collect one tick's worth of metrics across all devices.'''
        return [m for d in self.devices for m in d.sample(t)]