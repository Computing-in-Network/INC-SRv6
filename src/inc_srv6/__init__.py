"""Pure L3 INC-SRv6 discrete-event experiments."""
from .packet import Packet, SRH
from .engine import Simulation
from .topology import Topology

PROTOCOLS = ('INC-SRv6', 'OSPF-SRv6', 'AODV-L3', 'OLSR-L3', 'Q-Routing-L3',
             'AntHocNet-L3', 'INC-SRv6-OriginOnly', 'INC-SRv6-NoClone',
             'INC-SRv6-SmallStep', 'INC-SRv6-NoFastFailover', 'INC-SRv6-uSID')
