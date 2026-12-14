'''FactoryFaker: orchestrator = config -> machines, clock, tick loop -> publisher.'''
import time
from .machine import Machine
from .device import Device, SensorSpec
from .metrics import MetricData

class FactoryFaker:
    '''Loads config, builds the floor, drives the clock, hands batches to a publisher.'''

    def __init__(self, machines: list[Machine], publisher, tick_seconds: float = 1.0):
        self.machines = machines
        self.publisher = publisher
        self.tick_seconds = tick_seconds
        self.t = 0.0
    
    @classmethod
    def from_config(cls, machines_cfg, publisher, tick_seconds: float = 1.0):
        '''Build from already parsed config sections (machines list of dicts).'''
        machines = [
            Machine(m['name'], [
                Device(d['name'], [
                    SensorSpec(s['type'], s['name'], s.get('unit', ''), s.get('params', {})) for s in d['sensors']
                ])
                for d in m['devices']
            ])
            for m in machines_cfg
        ]
        return cls(machines, publisher, tick_seconds)
    
    def connect_publisher(self) -> None:
        '''Hand machine topology to publisher once, before ticking'''
        # self.publisher.publish_births(self.machines[0])
        for machine in self.machines:
            self.publisher.publish_births(machine)
    
    def tick(self) -> None:
        '''Advance sim time by oine tick and publish the flattened batch.'''
        self.t += self.tick_seconds
        tick_batches: dict[str, dict[str, list[MetricData]]] = {}
        for machine in self.machines:
            tick_batches[machine.name] = {}
            for device in machine.devices:
                tick_batches[machine.name][device.name] = device.sample(self.t)
        self.publisher.publish(tick_batches)
    
    def run(self) -> None:
        '''Loop forever (Ctrl-C to stop) - sleep-tied to wall clock for now.'''
        try:
            while True:
                self.tick()
                time.sleep(self.tick_seconds)
        except KeyboardInterrupt:
            pass