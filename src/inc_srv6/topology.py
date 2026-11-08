"""Deterministic waypoint motion and exact quadratic geometric contact intervals."""
import math
import random
from bisect import bisect_right

SCENARIOS = {
 'S1_Cruise_15mps': (10,20,0,'none'),
 'S2_Cruise_25mps': (20,30,0,'none'),
 'S3_HighSpeed_35mps': (30,40,0,'none'),
 'S4_Extreme_45mps': (35,50,0,'none'),
 'S5_SingleHubFault_10pct': (20,30,.1,'hub'),
 'S6_SingleHubFault_20pct': (20,30,.2,'hub'),
 'S7_SingleAreaFault_20pct': (20,30,.2,'area'),
 'S8_RepeatedChurn_10pct': (20,30,.1,'churn'),
 'S9_RepeatedChurn_20pct': (20,30,.2,'churn'),
 'S10_HighSpeed_Churn_20pct': (30,40,.2,'churn'),
}

class Topology:
    def __init__(self, seed, scenario, n=200, horizon=50., radius=220.):
        self.seed, self.scenario, self.n = seed, scenario, n
        self.horizon, self.radius = horizon, radius
        rng = random.Random(seed)
        lo, hi, fraction, fault = SCENARIOS[scenario]
        self.times = [0.]
        self.points = [[[rng.uniform(0,1500), rng.uniform(0,1500), rng.uniform(0,300)] for _ in range(n)]]
        # Every leg aims at an independently drawn waypoint; boundary arrivals
        # introduce an exact breakpoint, never an approximate sampled link check.
        self.legs = [[] for _ in range(n)]
        for u in range(n):
            t, p = 0., self.points[0][u]
            while t < horizon-1e-9:
                target = [rng.uniform(0,1500), rng.uniform(0,1500), rng.uniform(0,300)]
                dist = math.dist(p,target)
                speed = rng.uniform(lo,hi)
                dt = min(dist/speed, horizon-t)
                if dt < 1e-9:
                    continue
                velocity = tuple((target[k]-p[k])*speed/dist for k in range(3))
                self.legs[u].append((t,t+dt,tuple(p),velocity))
                p = [p[k]+velocity[k]*dt for k in range(3)]
                t += dt
        self.leg_starts = [[leg[0] for leg in legs] for legs in self.legs]
        self.position_cache = {}
        self.intervals, self.events = {}, []
        for u in range(n):
            for v in range(u+1,n):
                spans = self._contacts(u,v)
                if spans:
                    self.intervals[u,v] = spans
                    for a,b in spans:
                        self.events.append((a,True,u,v))
                        self.events.append((b,False,u,v))
        self.events.sort(key=lambda e:(e[0], e[1]))
        # Identical endpoint pairs and starts across protocols, no connectivity oracle.
        traffic = random.Random(seed+99991)
        self.flows = []
        for _ in range(40):
            s,d = traffic.sample(range(n),2)
            self.flows.append((s,d,traffic.uniform(2,4)))

        endpoints = {v for s,d,_ in self.flows for v in (s,d)}
        relays = [u for u in range(n) if u not in endpoints]
        self.failures = []
        count = min(len(relays), round(n*fraction))
        if fault == 'hub':
            # Highest instantaneous degree at the fault time defines central relays.
            degree = [0]*n
            for (u,v), spans in self.intervals.items():
                if any(a <= 15 < b for a,b in spans):
                    degree[u] += 1
                    degree[v] += 1
            victims = sorted(relays, key=lambda u:(-degree[u],u))[:count]
            self.failures = [(15.,False,u) for u in victims]
        elif fault == 'area':
            center = self.position(rng.randrange(n),15.)
            victims = sorted(relays,key=lambda u:math.dist(self.position(u,15.),center))[:count]
            self.failures = [(15.,False,u) for u in victims]
        elif fault == 'churn':
            for t in (12.,22.,32.):
                for u in rng.sample(relays,count):
                    self.failures.extend([(t,False,u),(t+4,True,u)])

    def position(self,u,t):
        cached = self.position_cache.get(u)
        if cached is not None and cached[0] == t: return cached[1]
        legs = self.legs[u]
        idx = min(len(legs)-1,bisect_right(self.leg_starts[u],t)-1)
        a,b,p,w = legs[idx]
        dt = t-a
        point = (p[0]+w[0]*dt,p[1]+w[1]*dt,p[2]+w[2]*dt)
        self.position_cache[u] = (t,point)
        return point

    def distance(self,u,v,t):
        return math.dist(self.position(u,t),self.position(v,t))

    def _contacts(self,u,v):
        out, i, j = [], 0, 0
        left, right = self.legs[u],self.legs[v]
        while i < len(left) and j < len(right):
            a,b,p,w = left[i]
            c,d,q,z = right[j]
            start,end = max(a,c),min(b,d)
            delta = [p[k]+w[k]*(start-a)-q[k]-z[k]*(start-c) for k in range(3)]
            vel = [w[k]-z[k] for k in range(3)]
            A, B, C = sum(x*x for x in vel), 2*sum(x*y for x,y in zip(delta,vel)), sum(x*x for x in delta)-self.radius**2
            low,high = 0.,end-start
            if A < 1e-18:
                valid = C <= 0
            else:
                disc = B*B-4*A*C
                valid = disc >= 0
                if valid:
                    root = math.sqrt(disc)
                    low,high = max(low,(-B-root)/(2*A)), min(high,(-B+root)/(2*A))
            if valid and high-low > 1e-10:
                x,y = start+low,start+high
                if out and abs(out[-1][1]-x)<1e-8:
                    out[-1] = (out[-1][0],y)
                else:
                    out.append((x,y))
            if b <= d: i += 1
            if d <= b: j += 1
        return out
