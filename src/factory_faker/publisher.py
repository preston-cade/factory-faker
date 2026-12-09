'''Publisher: Send the formatted data to the MQTT broker client'''
import json, os, time, threading
import paho.mqtt.client as mqtt
from .device import Device
from .machine import Machine
from .metrics import MetricData
import pysparkplug as psp
import itertools

# data types from pysparkplug
PSP_DATATYPES: dict[type, psp.DataType] = {
    float: psp.DataType.FLOAT,
    int: psp.DataType.INT64,
    bool: psp.DataType.BOOLEAN,
    str: psp.DataType.STRING
}

GROUP_ID = 'factory-faker'

class PahoJsonPublisher:
    '''Debug/verification publisher: plain JSON on human-readable topics to verify connection.'''
    def __init__(self, client=None):
        self._client = client if client is not None else self._build_client()
        self._connect(self._client)

    def _connect(self, c):
        user = os.environ.get("MQTT_USER")
        pw = os.environ.get("MQTT_PASS")
        if user:
            c.username_pw_set(user, pw)
        host = os.environ.get("MQTT_HOST", "localhost")
        port = int(os.environ.get("MQTT_PORT", 1883))
        result = c.connect(host, port)
        if result != 0:
            raise ConnectionError(f"MQTT connect failed, code {result}")
        c.loop_start()
    
    def _build_client(self):
        c = mqtt.Client()
        c.username_pw_set(os.environ.get('MQTT_USER'), os.environ.get('MQTT_PASS'))
        c.connect(os.environ.get('MQTT_HOST', 'localhost'), int(os.environ.get('MQTT_PORT', 1883)))
        return c
    
    def publish(self, tick_batches: dict[str, dict[str, list[MetricData]]]) -> None:
        for machine_name, devices in tick_batches.items():
            for device_name, metrics in devices.items():
                topic = f'factory/{machine_name}/{device_name}'
                payload = json.dumps([
                    {'name': m.name, 'value': m.value, 'ts': m.timestamp}
                    for m in metrics
                ])
                self._client.publish(topic, payload)

class SparkplugPublisher:
    NODE_CONTROL_REBIRTH = 'Node Control/Rebirth'
    SPB_SEQ_LIMIT = 256 # Sparkplug B sequence from 0-255
    rebirth_lock = threading.Lock()
    def __init__(self, client=None):
        self._client = client if client is not None else self._build_client()
        self._edges: dict[str, psp.EdgeNode] = {}
    
    def _build_client(self):
        return psp.Client(
            client_id='sim_edge_node_01', # I think we want this to be the machine name
            username=os.environ.get('MQTT_USER'),
            password=os.environ.get('MQTT_PASS')
        )
    
    def handle_command(self, edge_node: psp.EdgeNode, message: psp.Message):
        '''Route an incoming command message'''
        print('node: ', edge_node)
        if not isinstance(message.payload, psp.NCmd): # Check that it is a node command
            return
        
        for metric in message.payload.metrics:
            if metric.name == self.NODE_CONTROL_REBIRTH and metric.value is True:
                # TODO: rebirth, starting with disconnect then reconnect, will potentially revice
                threading.Thread(
                    target=self._edge_node_rebirth,
                    args=(edge_node, ),
                    daemon=True
                ).start()
    
    def _edge_node_rebirth(self, edge_node: psp.EdgeNode):
        '''Edge Node Rebirth'''
        if not self.rebirth_lock.acquire(blocking=False):
            return
        try:
            edge_node.disconnect()
            time.sleep(0.5)
            edge_node.connect(host=os.environ.get('MQTT_HOST', 'broker'), port=int(os.environ.get('MQTT_PORT', 1883)))
        finally:
            self.rebirth_lock.release()
            
    
    def publish_births(self, machine: Machine):
        '''Build the wire mirror of a single machine, called once, pre ticks'''
        client = self._client
        edge_node = self._build_edge_node(machine, client)
        edge_node.connect(host=os.environ.get('MQTT_HOST', 'broker'), port=int(os.environ.get('MQTT_PORT', 1883)))
        self._edges[machine.name] = edge_node
        self._register_edge_node_devices(edge_node, machine)
    
    def _build_edge_node(self, machine: Machine, client: psp.Client) -> psp.EdgeNode:
        '''Translate one Machine into pysparkplug mirror'''
        node_metrics = [
            # psp.Metric(
            #     timestamp=self._now_ms(),
            #     name=self.NODE_CONTROL_REBIRTH,
            #     datatype=psp.DataType.BOOLEAN,
            #     value=False
            # )
        ] # May want something here
        edge_node = psp.EdgeNode(
            group_id=GROUP_ID,
            edge_node_id=machine.name,
            metrics=node_metrics,
            client=client,
            cmd_callback=self.handle_command
        )
        return edge_node
    
    # def _on_ncmd(self, edge_node: psp.EdgeNode, message: psp.Message) -> None:
    #     if not isinstance(message.payload, psp.NCmd):
    #         return
        
    #     for metric in message.payload.metrics:
    #         if metric.name == self.NODE_CONTROL_REBIRTH and metric.value is True:
    #             print('A', message)
    #             print('B', edge_node)
    #             self._rebirth_node(edge_node) # I think part of the issue is this receiving more than one thing
    
    # def _rebirth_node(self, edge_node: psp.EdgeNode) -> None:
    #     '''Trigger a spec-compliant in-session NBIRTH + DBIRTH sequence on an EdgeNode.'''
    #     setattr(edge_node, '_EdgeNode__seq_cycler', itertools.cycle(range(self.SPB_SEQ_LIMIT))) # Resets EdgeNode Sequence Cycler
    #     now = psp.get_current_timestamp()

    #     print('METRICS: ', edge_node.metrics)

    #     birth_metrics = [
    #         psp.Metric(
    #             timestamp=now,
    #             name=m.name,
    #             datatype=m.datatype,
    #             value=m.value,
    #             alias=m.alias,
    #             is_historical=m.is_historical,
    #             is_null=m.is_null,
    #             metadata=m.metadata
    #         )
    #         for m in edge_node.metrics
    #     ]
    #     birth_metrics.append(
    #         psp.Metric(
    #             timestamp=now,
    #             name='bdSeq',
    #             datatype=psp.DataType.INT64,
    #             value=edge_node._bd_seq
    #         )
    #     )
    #     # 1. Publish NBIRTH (seq = 0, preserving current bdSeq)
    #     nbirth_topic = psp.Topic(
    #         group_id=edge_node.group_id,
    #         message_type=psp.MessageType.NBIRTH,
    #         edge_node_id=edge_node.edge_node_id,
    #     )
    #     nbirth_payload = psp.NBirth(
    #         timestamp=now,
    #         seq=next(getattr(edge_node, '_EdgeNode__seq_cycler')),
    #         metrics=birth_metrics,
    #     )
    #     edge_node._client.publish(
    #         psp.Message(topic=nbirth_topic, payload=nbirth_payload, qos=psp.QoS.AT_MOST_ONCE, retain=False)
    #     )

    #     # 2. Immediately publish DBIRTH for every attached device (seq = 1, 2, ...)
    #     for device in edge_node.devices.values():
    #         print('Device metrics', device, device.metrics)
    #         device_now = psp.get_current_timestamp()
    #         dev_metrics = [
    #             psp.Metric(
    #                 timestamp=device_now,
    #                 name=m.name,
    #                 datatype=m.datatype,
    #                 value=m.value,
    #                 alias=m.alias,
    #                 is_historical=m.is_historical,
    #                 is_transient=m.is_transient,
    #                 is_null=m.is_null,
    #                 metadata=m.metadata
    #             )
    #             for m in device.metrics.values()
    #         ]
    #         dbirth_topic = psp.Topic(
    #             group_id=edge_node.group_id,
    #             message_type=psp.MessageType.DBIRTH,
    #             edge_node_id=edge_node.edge_node_id,
    #             device_id=device.device_id,
    #         )
    #         dbirth_payload = psp.DBirth(
    #             timestamp=device_now,
    #             seq=next(getattr(edge_node, '_EdgeNode__seq_cycler')),
    #             metrics=dev_metrics,
    #         )
    #         edge_node._client.publish(
    #             psp.Message(topic=dbirth_topic, payload=dbirth_payload, qos=psp.QoS.AT_MOST_ONCE, retain=False)
    #         )
    
    def _register_edge_node_devices(self, edge_node: psp.EdgeNode, machine: Machine):
        for device in machine.devices:
            psp_device = self._build_psp_device(device)
            edge_node.register(psp_device)
    
    def _build_psp_device(self, device: Device) -> psp.Device:
        '''Translate a factory-faker.device to pysparkplug Device'''
        metrics = [
            psp.Metric(
                timestamp=self._now_ms(),
                name=sensor.name,
                datatype=PSP_DATATYPES[sensor.DATATYPE],
                value=sensor._value # TODO: make a getter or soemthing to set an initial value of sorts for DBIRTH
            )
            for sensor in device.sensors
        ]
        return psp.Device(device_id=device.name, metrics=metrics)
    
    def _now_ms(self) -> int:
        return int(time.time() * 1000)
    
    def _declared_datatype(self, psp_device, metric_name: str) -> psp.DataType:
        return psp_device.metrics[metric_name].datatype

    def publish(self, tick_batches: dict[str, dict[str, list[MetricData]]]) -> None:
        for machine_name, devices in tick_batches.items():
            edge_node = self._edges[machine_name]                     # KeyError = machine never birthed
            psp_devices = edge_node.devices                            # {device_id: psp.Device}
            for device_name, metrics in devices.items():
                psp_device = psp_devices[device_name]                  # KeyError = undeclared device
                updated_metrics = [
                    psp.Metric(
                        timestamp=int(m.timestamp * 1000),
                        name=m.name,
                        datatype=self._declared_datatype(psp_device, m.name),
                        value=m.value
                    )
                    for m in metrics
                ]
                edge_node.update_device(device_name, updated_metrics)