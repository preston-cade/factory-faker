from .faker import FactoryFaker
from .publisher import PahoJsonPublisher, SparkplugPublisher

class PrintPublisher:
    """Phase-1 stub: prints batches. Replaced by paho/pysparkplug versions later."""
    def publish(self, batch) -> None:
        print("; ".join(f"{m.name}={m.value}" for m in batch))

def main() -> None:
    machines_cfg = [
        {"name": "cmp01",
         "devices": [
             {"name": "cmp01_unit", "sensors": [
                 {"type": "temperature", "name": "oil_temp", "unit": "°C",
                  "params": {"start": 20.0, "target": 75.0, "k": 0.08, "noise": 0.3}},
             ]},
             {"name": "cmp01_tank", "sensors": [
                 {"type": "temperature", "name": "tank_water_temp", "unit": "°C",
                  "params": {"start": 15.0, "target": 55.0, "k": 0.04, "noise": 0.2}},
             ]},
         ]},
         {"name": "cmp02",
          "devices": [
              {"name": "cmp02_unit", "sensors": [
                  {"type": "temperature", "name": "oil_temp", "unit": "°C",
                  "params": {"start": 20.0, "target": 75.0, "k": 0.08, "noise": 0.3}},
              ]},
              {"name": "cmp02_tank", "sensors": [
                  {"type": "temperature", "name": "tank_water_temp", "unit": "°C",
                  "params": {"start": 15.0, "target": 55.0, "k": 0.04, "noise": 0.2}},
              ]},
          ]},
    ]
    publisher = SparkplugPublisher()
    faker = FactoryFaker.from_config(machines_cfg, publisher)
    faker.connect_publisher() # For use with SparkplugPublisher involvement
    faker.run()

if __name__ == "__main__":
    main()