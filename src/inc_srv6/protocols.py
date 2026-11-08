"""Routing engines sharing the same L3 transmission and failure semantics."""
from collections import defaultdict, deque
from .packet import Packet, SRH
from .learning import LearningTable

class Router:
    def __init__(self,sim,node):
        self.sim,self.node = sim,node
        self.table = LearningTable()
        self.pending = defaultdict(list)
        self.cooldown = {}
        self.last_hello = -10.

    @property
    def now(self): return self.sim.now

    def control(self,v,mode,meta=None,gen=None):
        return Packet(self.node,v,SRH([v,self.node],0,mode,gen or self.sim.gen(),0),meta=meta or {})

    def beacon(self):
        p = self.control(self.node,'HELLO',{'neighbors':tuple(self.table.neighbors),'body_bytes':4*len(self.table.neighbors)})
        self.sim.multicast(self.node,p)

    def housekeeping(self):
        for v,t in list(self.table.neighbors.items()):
            if self.now-t > 3.2:
                self.table.remove(v,self.now)
        if self.now-self.last_hello >= 1.-1e-9:
            self.beacon(); self.last_hello = self.now

    def tick(self):
        self.sim.schedule(self.now+.25,self.tick)
        if self.sim.up[self.node]: self.housekeeping()

    def receive(self,u,p):
        self.table.discover([u],self.now)

    def unreachable(self,v,p,rollback):
        self.table.remove(v,self.now)
        self.sim.drop(p,'next_hop_unreachable')

class INCRouter(Router):
    def __init__(self,sim,node,variant):
        super().__init__(sim,node)
        self.table = LearningTable(origin_only=variant.endswith('OriginOnly'),small_step=variant.endswith('SmallStep'))
        self.budget = 0 if variant.endswith('NoClone') else 2
        self.fast = not variant.endswith('NoFastFailover')
        self.forwarded = set()
        self.answered_generations = set()

    def tick(self):
        super().tick()
        if self.sim.up[self.node]:
            for d in list(self.pending):
                if self.pending[d]: self.explore(d)

    def explore(self,d,bypass=False):
        if not self.table.neighbors: return
        if not bypass and self.now-self.cooldown.get(d,-10) < .05: return
        self.cooldown[d] = self.now
        self.sim.stats['explorations_originated'] += 1
        p = Packet.originate(self.node,d,'EXPLORE',self.sim.gen(),self.budget)
        self.forward(p)

    def data(self,p):
        candidates = self.table.candidates(p,self.now)
        if not self.table.confident(p.srh.target,candidates,self.now):
            self.pending[p.srh.target].append(p)
            self.explore(p.srh.target)
        else: self.forward(p)

    def release(self):
        for d in list(self.pending):
            if not self.pending[d]: continue
            probe = self.pending[d][0]
            c = self.table.candidates(probe,self.now)
            if self.table.confident(d,c,self.now):
                waiting,self.pending[d] = self.pending[d],[]
                for p in waiting: self.forward(p)

    def receive(self,u,p):
        super().receive(u,p)
        if p.srh.flags == 'HELLO': return
        p.srh.validate(self.node)
        if p.srh.flags in ('EXPLORE','ACK','DATA'):
            self.table.learn(p,self.now)
            self.release()
        if p.srh.segments_left == 0:
            if p.srh.flags == 'DATA': self.sim.deliver(p)
            elif p.srh.flags == 'EXPLORE' and p.srh.tag_gen_id not in self.answered_generations:
                self.answered_generations.add(p.srh.tag_gen_id)
                ack = p.ack()
                self.sim.send(self.node,ack.dst,ack)
            return
        if p.srh.flags == 'ACK':
            try: p.ack_advance()
            except ValueError as e: self.sim.drop(p,str(e)); return
            self.sim.send(self.node,p.dst,p)
        else: self.forward(p)

    def choose(self,c):
        return self.sim.rng.choice(c) if self.sim.rng.random()<.10 else c[0]

    def forward(self,p,retry=False):
        mode,d = p.srh.flags,p.srh.target
        if mode == 'EXPLORE' and not retry:
            if p.srh.tag_gen_id in self.forwarded:
                self.sim.stats['convergent_explorations'] += 1
                return
            self.forwarded.add(p.srh.tag_gen_id)
        candidates = self.table.candidates(p,self.now)
        if not candidates:
            self.sim.drop(p,'no_candidate'); return
        confident = self.table.confident(d,candidates,self.now)
        if mode == 'DATA':
            choices = candidates[:1]
            if confident:
                self.table.last[d] = self.now
                self.table.active[d] = self.now
            elif self.now-self.cooldown.get(d,-10) >= (.05 if self.node == p.src else .25):
                self.explore(d)
        elif confident: choices = candidates[:1]
        else:
            first = self.choose(candidates)
            choices = [first]
            if p.srh.tag_split_budget > 0 and len(candidates)>=2:
                choices.append(self.choose([v for v in candidates if v!=first]))
                self.sim.stats['clone_operations'] += 1
        split = len(choices)==2
        for v in choices:
            branch = p.clone() if split else p
            if split: branch.srh.tag_split_budget -= 1
            snapshot = (branch.srh.segment_list[:],branch.srh.segments_left,branch.dst,branch.hop_limit)
            try: branch.advance(v)
            except ValueError as e: self.sim.drop(branch,str(e)); continue
            self.sim.send(self.node,v,branch,snapshot)

    def unreachable(self,v,p,rollback):
        if not self.fast:
            self.sim.drop(p,'next_hop_unreachable_no_fast_failover'); return
        self.table.remove(v,self.now)
        self.table.repair.add(p.srh.target)
        self.sim.stats['fast_failovers'] += 1
        if p.srh.flags not in ('DATA','EXPLORE') or rollback is None:
            self.sim.drop(p,'next_hop_unreachable'); return
        segments,sl,da,hl = rollback
        p.srh.segment_list,p.srh.segments_left,p.dst,p.hop_limit = segments,sl,da,hl
        self.explore(p.srh.target,bypass=True)
        if self.table.candidates(p,self.now): self.forward(p,retry=True)
        elif p.srh.flags == 'DATA' and self.node == p.src:
            self.pending[p.srh.target].append(p)
        else: self.sim.drop(p,'failover_no_candidate')

class LinkStateRouter(Router):
    """Distributed LS databases; OLSR uses greedy two-hop MPR flooding."""
    def __init__(self,sim,node,olsr=False):
        super().__init__(sim,node)
        self.olsr = olsr
        self.database, self.sequences, self.twohop = {},{},{}
        self.seq,self.last_lsa = 0,-10.
        self.version,self.cache = 0,{}
        self.cache_at = -10.
        self.tree_cache = {}
        self.adjacency = {}
        self.reverse_adjacency = {}
        self.flood_seen = set()
        self.flood_pending = {}

    def tick(self):
        super().tick()
        if not self.sim.up[self.node]: return
        if self.now-self.last_lsa >= 2.-1e-9:
            self.last_lsa = self.now; self.seq += 1
            meta = {'origin':self.node,'seq':self.seq,'adj':tuple(self.table.neighbors),'born':self.now}
            self.install(meta)
            self.flood_seen.add((self.node,self.seq))
            self.flood(meta,None)

    def install(self,meta):
        o,seq = meta['origin'],meta['seq']
        if seq <= self.sequences.get(o,-1): return False
        self.sequences[o] = seq
        self.database[o] = (meta['adj'],meta['born'])
        self.version += 1
        return True

    def mprs(self):
        direct = set(self.table.neighbors)
        uncovered = set().union(*(set(self.twohop.get(v,())) for v in direct)) - direct - {self.node}
        selected = set()
        while uncovered:
            best = max(sorted(direct-selected),key=lambda v:len(uncovered & set(self.twohop.get(v,()))),default=None)
            if best is None or not (uncovered & set(self.twohop.get(best,()))): break
            selected.add(best); uncovered -= set(self.twohop.get(best,()))
        return selected

    def flood(self,meta,sender):
        key = (meta['origin'],meta['seq'])
        empty = not self.flood_pending
        self.flood_pending[key] = {k:meta[k] for k in ('origin','seq','adj','born')}
        if empty:
            self.sim.schedule(self.now+.01,self.flush_flood)

    def flush_flood(self):
        if not self.flood_pending: return
        records = tuple(self.flood_pending.values())
        self.flood_pending.clear()
        body = {'records':records,
                'relays':tuple(self.mprs()) if self.olsr else None,
                'body_bytes':sum(12+4*len(m['adj']) for m in records)}
        self.sim.multicast(self.node,self.control(self.node,'TC' if self.olsr else 'LSA',body))

    def tree(self, start, avoid=None, reverse=False):
        # Reuse one graph snapshot and one tree for all destinations/LFA neighbors.
        if self.now-self.cache_at >= .5:
            self.tree_cache.clear()
            self.cache_at = self.now
            self.adjacency = {u:adj for u,(adj,born) in self.database.items()
                              if self.now-born <= 6.2}
            self.adjacency[self.node] = tuple(self.table.neighbors)
            back = {}
            for u,neighbors in self.adjacency.items():
                for v in neighbors: back.setdefault(v,[]).append(u)
            self.reverse_adjacency = back
        key = (start, avoid, reverse)
        if key not in self.tree_cache:
            graph = self.reverse_adjacency if reverse else self.adjacency
            parent, queue = {start:None}, deque([start])
            while queue:
                u = queue.popleft()
                for v in graph.get(u,()):
                    if v not in parent and v != avoid:
                        parent[v] = u
                        queue.append(v)
            self.tree_cache[key] = parent
            self.sim.stats['spf_tree_builds'] += 1
        return self.tree_cache[key]

    def path(self,d,start=None,avoid=None):
        start = self.node if start is None else start
        reverse = start != self.node
        parent = self.tree(d if reverse else start,avoid,reverse)
        cur = start if reverse else d
        if cur not in parent: return None
        path = []
        while cur is not None:
            path.append(cur)
            cur = parent[cur]
        return path if reverse else path[::-1]

    def data(self,p):
        path = self.path(p.srh.target)
        if not path or len(path)>17:
            self.sim.drop(p,'no_route'); return
        if self.olsr:
            self.forward_hop(p,path[1])
        else:
            p.srh = SRH(list(reversed(path)),len(path)-1,'DATA',p.srh.tag_gen_id,0)
            self.source_forward(p)

    def forward_hop(self,p,v):
        snapshot = (p.srh.segment_list[:],p.srh.segments_left,p.dst,p.hop_limit)
        try: p.advance(v)
        except ValueError as e: self.sim.drop(p,str(e)); return
        self.sim.send(self.node,v,p,snapshot)

    def source_forward(self,p):
        if p.hop_limit<=0: self.sim.drop(p,'hop_limit'); return
        rollback = (p.srh.segment_list[:],p.srh.segments_left,p.dst,p.hop_limit)
        p.srh.segments_left -= 1; p.hop_limit -= 1
        p.dst = p.srh.segment_list[p.srh.segments_left]
        self.sim.send(self.node,p.dst,p,rollback)

    def receive(self,u,p):
        super().receive(u,p)
        if p.srh.flags == 'HELLO': self.twohop[u] = p.meta.get('neighbors',()); return
        if p.srh.flags in ('LSA','TC'):
            relay = p.meta.get('relays') is None or self.node in p.meta['relays']
            for meta in p.meta.get('records',(p.meta,)):
                self.install(meta)
                key = (meta['origin'],meta['seq'])
                if relay and key not in self.flood_seen:
                    self.flood_seen.add(key)
                    self.flood(meta,u)
            return

        if p.srh.target == self.node: self.sim.deliver(p); return
        if self.olsr:
            path = self.path(p.srh.target)
            if path: self.forward_hop(p,path[1])
            else: self.sim.drop(p,'no_route')
        else: self.source_forward(p)

    def unreachable(self,v,p,rollback):
        self.table.remove(v,self.now)
        if self.olsr or p.srh.flags!='DATA' or rollback is None:
            self.sim.drop(p,'next_hop_unreachable'); return
        # One-hop LFA: neighbor distance to D < neighbor distance to repair node
        # plus repair node distance to D, evaluated using the local LS database.
        target = p.srh.target
        primary=self.path(target)
        for alt in sorted(self.table.neighbors):
            if not self.sim.link(self.node,alt): continue
            tail,back=self.path(target,alt,self.node),self.path(self.node,alt)
            if tail and primary and (not back or len(tail)-1 < len(back)+len(primary)-2):
                # Repair source-route at the current router with one LFA neighbor.
                if len(tail)+1 > p.hop_limit+2: continue
                path=[self.node]+tail
                p.srh=SRH(list(reversed(path)),len(path)-1,'DATA',p.srh.tag_gen_id,0)
                p.dst=self.node
                self.sim.stats['lfa_repairs'] += 1
                self.source_forward(p); return
        self.sim.drop(p,'lfa_unavailable')

class ReactiveRouter(Router):
    """RREQ/RREP/RERR or forward/backward ants with pheromone diffusion."""
    def __init__(self,sim,node,ant=False):
        super().__init__(sim,node)
        self.ant=ant
        self.routes,self.route_expiry={},{}
        self.seen=set()
        self.pheromone=defaultdict(dict)
        self.last_proactive=-10.

    def tick(self):
        super().tick()
        if not self.sim.up[self.node]: return
        for d in list(self.pending):
            if self.pending[d]: self.request(d)
        if self.ant and self.now-self.last_proactive>=2:
            self.last_proactive=self.now
            for d in sorted(self.routes):
                if self.route_expiry.get(d,0)>self.now: self.request(d,proactive=True)
            for v in sorted(self.table.neighbors):
                hints={d:max(w.values()) for d,w in self.pheromone.items() if w}
                if hints: self.sim.send(self.node,v,self.control(v,'DIFFUSE',{'hints':hints,'body_bytes':8*len(hints)}))
            for w in self.pheromone.values():
                for v in w: w[v]*=.9

    def request(self,d,proactive=False):
        if self.now-self.cooldown.get(d,-10)<.5: return
        self.cooldown[d]=self.now
        gen=self.sim.gen()
        meta={'origin':self.node,'target':d,'path':[self.node],'gen':gen,'proactive':proactive}
        self.seen.add(gen)
        self.flood_request(meta,None)

    def flood_request(self,meta,sender):
        neighbors=[v for v in sorted(self.table.neighbors) if v not in meta['path']]
        if self.ant:
            weights=self.pheromone[meta['target']]
            neighbors.sort(key=lambda v:(-weights.get(v,0),v))
            if meta['proactive']:
                neighbors=([self.sim.rng.choice(neighbors)] if neighbors and self.sim.rng.random()<.1 else neighbors[:1])
            else: neighbors=neighbors[:2] if self.sim.rng.random()>=.1 else self.sim.rng.sample(neighbors,min(2,len(neighbors)))
        body=dict(meta,body_bytes=16+4*len(meta['path']))
        if not self.ant:
            self.sim.multicast(self.node,self.control(self.node,'RREQ',body,meta['gen']))
        else:
            for v in neighbors:
                self.sim.send(self.node,v,self.control(v,'FANT',body,meta['gen']))

    def install(self,d,next_hop,hops):
        self.routes[d]=next_hop;self.route_expiry[d]=self.now+8
        if self.ant:
            w=self.pheromone[d]
            for v in w: w[v]*=.7
            w[next_hop]=w.get(next_hop,0)+.3/max(1,hops)
        waiting,self.pending[d]=self.pending[d],[]
        for data in waiting: self.data(data)

    def data(self,p):
        d=p.srh.target
        if self.route_expiry.get(d,0)<=self.now or self.routes.get(d) not in self.table.neighbors:
            self.pending[d].append(p);self.request(d);return
        candidates=self.table.candidates(p,self.now)
        if self.ant:
            w=self.pheromone[d]
            candidates.sort(key=lambda v:(-w.get(v,0),v))
            v=(self.sim.rng.choice(candidates) if candidates and self.sim.rng.random()<.1 else candidates[0] if candidates else None)
        else: v=self.routes[d]
        if v not in candidates:
            self.sim.drop(p,'route_loop');return
        snapshot=(p.srh.segment_list[:],p.srh.segments_left,p.dst,p.hop_limit)
        try: p.advance(v)
        except ValueError as e:self.sim.drop(p,str(e));return
        self.sim.send(self.node,v,p,snapshot)

    def receive(self,u,p):
        super().receive(u,p)
        mode=p.srh.flags
        if mode=='HELLO':return
        if mode=='DATA':
            if p.srh.target==self.node:self.sim.deliver(p)
            else:self.data(p)
        elif mode in ('RREQ','FANT'):
            m=p.meta
            if m['gen'] in self.seen:return
            self.seen.add(m['gen'])
            path=m['path']+[self.node]
            if len(path)>17:return
            if self.node==m['target']:
                r=Packet.routed(list(reversed(path)),'BANT' if self.ant else 'RREP',m['gen'],meta={'target':self.node,'path':path,'body_bytes':12+4*len(path)})
                self.reply_forward(r)
            else:self.flood_request(dict(m,path=path),u)
        elif mode in ('RREP','BANT'):
            self.install(p.meta['target'],u,p.srh.last_entry-p.srh.segments_left)
            if p.srh.segments_left>0:self.reply_forward(p)
        elif mode=='RERR':
            d=p.meta['target']
            if self.routes.get(d)==u:
                self.routes.pop(d,None);self.route_expiry.pop(d,None)
                self.notify_error(d,u,p.meta['gen'])
        elif mode=='DIFFUSE':
            for d,value in p.meta['hints'].items():
                w=self.pheromone[d];w[u]=max(w.get(u,0),.05*value)

    def reply_forward(self,p):
        p.srh.segments_left-=1
        p.dst=p.srh.segment_list[p.srh.segments_left]
        self.sim.send(self.node,p.dst,p)

    def notify_error(self,d,exclude,gen):
        for v in sorted(self.table.neighbors):
            if v!=exclude:self.sim.send(self.node,v,self.control(v,'RERR',{'target':d,'gen':gen,'body_bytes':12},gen))

    def unreachable(self,v,p,rollback):
        self.table.remove(v,self.now)
        if p.srh.flags=='DATA':
            d=p.srh.target
            self.routes.pop(d,None);self.route_expiry.pop(d,None)
            self.notify_error(d,v,self.sim.gen())
            self.request(d)
        self.sim.drop(p,'next_hop_unreachable')

class QRouter(Router):
    def __init__(self,sim,node):
        super().__init__(sim,node)
        self.q=defaultdict(dict)
        self.eta=.3

    def best(self,d):
        if d==self.node:return 0.
        if not self.table.neighbors:return .1
        return min(self.q[d].get(v,.01) for v in self.table.neighbors)

    def data(self,p):
        d=p.srh.target
        c=self.table.candidates(p,self.now)
        if not c:self.sim.drop(p,'no_candidate');return
        c.sort(key=lambda v:(self.q[d].get(v,.01),v))
        v=self.sim.rng.choice(c) if self.sim.rng.random()<.1 else c[0]
        p.meta['q_sent']=self.now
        snapshot=(p.srh.segment_list[:],p.srh.segments_left,p.dst,p.hop_limit)
        try:p.advance(v)
        except ValueError as e:self.sim.drop(p,str(e));return
        self.sim.send(self.node,v,p,snapshot)

    def receive(self,u,p):
        super().receive(u,p)
        if p.srh.flags=='DATA':
            d=p.srh.target
            feedback=self.control(u,'QFEEDBACK',{'target':d,'estimate':self.best(d),'delay':self.now-p.meta['q_sent'],'body_bytes':20})
            self.sim.send(self.node,u,feedback)
            if d==self.node:self.sim.deliver(p)
            else:self.data(p)
        elif p.srh.flags=='QFEEDBACK':
            d=p.meta['target'];old=self.q[d].get(u,.01)
            self.q[d][u]=(1-self.eta)*old+self.eta*(p.meta['delay']+p.meta['estimate'])

    def unreachable(self,v,p,rollback):
        self.table.remove(v,self.now)
        for w in self.q.values():w.pop(v,None)
        self.sim.drop(p,'next_hop_unreachable')


def make_routers(sim,protocol):
    if protocol.startswith('INC-SRv6'):return [INCRouter(sim,u,protocol) for u in range(sim.n)]
    if protocol in ('OSPF-SRv6','OLSR-L3'):return [LinkStateRouter(sim,u,protocol=='OLSR-L3') for u in range(sim.n)]
    if protocol in ('AODV-L3','AntHocNet-L3'):return [ReactiveRouter(sim,u,protocol=='AntHocNet-L3') for u in range(sim.n)]
    if protocol=='Q-Routing-L3':return [QRouter(sim,u) for u in range(sim.n)]
    raise ValueError(protocol)
