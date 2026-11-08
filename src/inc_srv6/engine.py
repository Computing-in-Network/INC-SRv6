"""Shared pure L3 event engine: directed FIFO, serialization and egress feedback."""
import heapq
import itertools
import random
from collections import Counter, defaultdict, deque
from .packet import Packet, SRH

class Simulation:
    def __init__(self, topology, protocol='INC-SRv6', duration=40., drain=10.):
        from .protocols import make_routers
        self.topology, self.protocol = topology, protocol
        self.n, self.duration, self.horizon = topology.n, duration, duration+drain
        self.now, self.serial, self.generation = 0., itertools.count(), 0
        self.events, self.graph = [], [set() for _ in range(self.n)]
        self.up = [True]*self.n
        self.queues = defaultdict(deque)
        self.rng = random.Random(topology.seed+713)
        self.stride = 4 if protocol.endswith('uSID') else 16
        self.stats, self.drops = Counter(), Counter()
        self.generated, self.delivered, self.latencies = {}, {}, []
        self.bins = defaultdict(lambda: [0,0])
        self.routers = make_routers(self,protocol)

    def schedule(self,t,fn,*args):
        if t <= self.horizon:
            heapq.heappush(self.events,(t,next(self.serial),fn,args))

    def gen(self):
        self.generation += 1
        if self.generation >= 2**32: raise OverflowError('generation ID exhausted')
        return self.generation

    def link(self,u,v):
        return self.up[u] and self.up[v] and v in self.graph[u]

    def geometry(self,active,u,v):
        if active:
            self.graph[u].add(v); self.graph[v].add(u)
        else:
            self.graph[u].discard(v); self.graph[v].discard(u)

    def failure(self,active,u):
        self.up[u] = active

    def prepare_wire(self,p):
        if p.srh.flags not in ('EXPLORE','ACK'):
            p.meta['l3_only'] = (p.srh.flags != 'DATA' or
                                     self.protocol not in ('OSPF-SRv6',) and
                                     not self.protocol.startswith('INC-SRv6'))

    def multicast(self,u,p):
        """One link-local L3 transmission; receivers share serialization cost."""
        if not self.up[u]: return
        self.prepare_wire(p)
        q = self.queues[u,None]
        if len(q) >= 128:
            self.drop(p,'queue_full'); return
        q.append((p,None))
        if len(q) == 1:
            self.schedule(self.now+20e-6,self.dequeue_multicast,u)

    def dequeue_multicast(self,u):
        q = self.queues[u,None]
        if not q: return
        p,_ = q[0]
        if self.up[u]:
            size = p.wire_bytes(self.stride)
            self.stats['control_tx_packets'] += 1
            self.stats['control_tx_bytes'] += size
            self.stats['multicast_tx_packets'] += 1
            serial = size*8/10e6
            for v in sorted(self.graph[u]):
                if self.up[v]:
                    prop = self.topology.distance(u,v,self.now)/3e8
                    self.schedule(self.now+serial+prop,self.arrive,u,v,p.clone())
        else:
            serial = 0.
            self.drop(p,'node_down')
        self.schedule(self.now+serial,self.complete_multicast,u)

    def complete_multicast(self,u):
        q = self.queues[u,None]
        if q: q.popleft()
        if q: self.schedule(self.now+20e-6,self.dequeue_multicast,u)

    def send(self,u,v,p,rollback=None):
        if not self.up[u]:
            self.drop(p,'node_down'); return
        if not self.link(u,v):
            self.stats['egress_unreachable'] += 1
            self.routers[u].unreachable(v,p,rollback)
            return
        self.prepare_wire(p)
        q = self.queues[u,v]
        if len(q) >= 128:
            self.drop(p,'queue_full'); return
        q.append((p,rollback))
        if len(q) == 1:
            self.schedule(self.now+20e-6,self.dequeue,u,v)

    def dequeue(self,u,v):
        q = self.queues[u,v]
        if not q: return
        p,rollback = q[0]
        if not self.link(u,v):
            q.popleft()
            self.stats['egress_unreachable'] += 1
            self.routers[u].unreachable(v,p,rollback)
            if q: self.schedule(self.now+20e-6,self.dequeue,u,v)
            return
        size = p.wire_bytes(self.stride)
        mode = 'data' if p.srh.flags == 'DATA' else 'control'
        self.stats[mode+'_tx_packets'] += 1
        self.stats[mode+'_tx_bytes'] += size
        serial = size*8/10e6
        prop = self.topology.distance(u,v,self.now)/3e8
        self.schedule(self.now+serial+prop,self.arrive,u,v,p)
        self.schedule(self.now+serial,self.complete,u,v)

    def complete(self,u,v):
        q = self.queues[u,v]
        if q: q.popleft()
        if q: self.schedule(self.now+20e-6,self.dequeue,u,v)

    def arrive(self,u,v,p):
        # A contact that ends while bits are on the wire cannot deliver the packet.
        if not self.link(u,v):
            self.drop(p,'inflight_link_down'); return
        self.routers[v].receive(u,p)

    def drop(self,p,reason):
        self.drops[reason] += 1

    def deliver(self,p):
        if p.data_id in self.delivered: return
        self.delivered[p.data_id] = self.now
        self.latencies.append(self.now-p.born)
        self.bins[int(p.born)][1] += 1

    def generate(self,s,d,ident):
        self.generated[ident] = (self.now,s,d)
        self.bins[int(self.now)][0] += 1
        p = Packet.originate(s,d,'DATA',self.gen(),payload=512,data_id=ident,born=self.now)
        if self.up[s]: self.routers[s].data(p)
        else: self.drop(p,'source_down')

    def run(self):
        for t,active,u,v in self.topology.events:
            self.schedule(t,self.geometry,active,u,v)
        for t,active,u in self.topology.failures:
            self.schedule(t,self.failure,active,u)
        for u,r in enumerate(self.routers):
            self.schedule(.001+u*.00001,r.tick)
        ident = 0
        for s,d,start in self.topology.flows:
            t = start
            while t < self.duration:
                self.schedule(t,self.generate,s,d,ident)
                t += .125; ident += 1
        while self.events:
            t,_,fn,args = heapq.heappop(self.events)
            self.now = t
            fn(*args)
        for r in self.routers:
            for pending in getattr(r,'pending',{}).values():
                for p in pending: self.drop(p,'pending_at_horizon')
        return self.result()

    def result(self):
        delays = sorted(self.latencies)
        fault_times = sorted({t for t,up,u in self.topology.failures if not up})
        recovery = []
        for fault in fault_times:
            before = [self.bins[b] for b in range(max(2,int(fault)-4),int(fault))]
            baseline = sum(x[1] for x in before)/max(1,sum(x[0] for x in before))
            target = .9*baseline
            found = None
            # Two consecutive one-second generation cohorts, eventual delivery.
            for b in range(int(fault),min(int(fault)+10,int(self.duration)-1)):
                if baseline > 0 and all(self.bins[k][0] and self.bins[k][1]/self.bins[k][0]>=target for k in (b,b+1)):
                    found = b+2-fault; break
            recovery.append({'fault_time_s':fault,'baseline_pdr':baseline,'recovery_s':found})
        connected = sum(b-a for spans in self.topology.intervals.values() for a,b in spans)
        return {
          'scenario':self.topology.scenario,'seed':self.topology.seed,'protocol':self.protocol,
          'generated':len(self.generated),'delivered':len(self.delivered),
          'pdr':len(self.delivered)/max(1,len(self.generated)),
          'mean_delay_ms':1000*sum(delays)/len(delays) if delays else None,
          'p95_delay_ms':1000*delays[min(len(delays)-1,__import__('math').ceil(.95*len(delays))-1)] if delays else None,
          'control_packets':self.stats['control_tx_packets'],'control_bytes':self.stats['control_tx_bytes'],
          'data_tx_packets':self.stats['data_tx_packets'],'data_tx_bytes':self.stats['data_tx_bytes'],
          'stats':dict(self.stats),'drop_events':dict(self.drops),
          'fault_recovery':recovery,'delivery_cohorts':dict(sorted(self.bins.items())),
          'time_average_geometric_degree':2*connected/self.horizon/self.n,
        }
