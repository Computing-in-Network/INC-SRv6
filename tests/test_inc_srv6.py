"""Behavioral tests for SRH invariants, learning, queues and routing engines."""
import math
import unittest
from collections import deque
from inc_srv6 import Packet, SRH, Simulation, Topology, PROTOCOLS
from inc_srv6.learning import LearningTable

class FixtureTopology:
    n=5;seed=1001;scenario='fixture';horizon=50.
    flows=[];failures=[]
    intervals={(0,1):[(0,50)],(1,2):[(0,50)],(2,3):[(0,50)],(1,4):[(0,50)],(3,4):[(0,50)]}
    events=[(0,True,u,v) for u,v in intervals]
    def position(self,u,t):return (u*30.,0.,0.)
    def distance(self,u,v,t):return abs(u-v)*30.

def fixture(protocol='INC-SRv6'):
    s=Simulation(FixtureTopology(),protocol)
    for _,_,u,v in s.topology.events:s.geometry(True,u,v)
    for u,r in enumerate(s.routers):r.table.discover(s.graph[u],0)
    return s

def drain(s,until=.2):
    import heapq
    while s.events and s.events[0][0]<=until:
        t,_,fn,args=heapq.heappop(s.events);s.now=t;fn(*args)

class PointerTests(unittest.TestCase):
    def test_origin_invariants(self):
        p=Packet.originate(7,12,gen=2)
        self.assertEqual((len(p.srh.segment_list),p.srh.last_entry,p.srh.segments_left),(17,16,16))
        self.assertEqual((p.srh.target,p.srh.segment_list[-1],p.dst),(12,7,7))
        p.srh.validate(7)

    def test_every_forward_and_reverse_pointer(self):
        for hops in range(1,17):
            with self.subTest(hops=hops):
                p=Packet.originate(0,hops)
                for v in range(1,hops+1):
                    p.advance(v);p.srh.validate(v)
                    if v<hops:self.assertEqual(p.srh.segments_left,16-v)
                self.assertEqual(p.srh.segment_list,list(reversed(range(hops+1))))
                self.assertEqual(p.srh.segments_left,0)
                ack=p.ack()
                self.assertEqual(ack.srh.segment_list,list(range(hops+1)))
                for v in range(hops-1,-1,-1):
                    self.assertEqual(ack.dst,v);ack.srh.validate(v)
                    if v:ack.ack_advance()
                self.assertEqual(ack.srh.segments_left,0)

    def test_stack_exhaustion(self):
        p=Packet.originate(0,99)
        for v in range(1,16):p.advance(v)
        with self.assertRaisesRegex(ValueError,'srh_sl_exhausted'):p.advance(16)
        p.advance(99)
        self.assertEqual(len(p.srh.segment_list),17)

    def test_hop_limit(self):
        p=Packet.originate(0,1,hop_limit=0)
        with self.assertRaisesRegex(ValueError,'hop_limit'):p.advance(1)

    def test_direct_compaction_and_wire_size(self):
        p=Packet.originate(0,3,'DATA',payload=512)
        self.assertEqual(p.wire_bytes(),592)
        self.assertEqual(p.wire_bytes(4),568)
        p.advance(1);p.advance(3)
        self.assertEqual(p.srh.segment_list,[3,1,0])
        self.assertEqual(p.wire_bytes(),608)
        self.assertEqual(p.wire_bytes(4),572)

    def test_clone_isolation(self):
        p=Packet.originate(0,3);q=p.clone();q.advance(1)
        self.assertEqual(p.srh.segments_left,16)
        self.assertIsNone(p.srh.segment_list[15])

class LearningTests(unittest.TestCase):
    def setUp(self):
        self.t=LearningTable();self.t.discover([1,2,3,4],0)

    def test_normalization_and_new_batch_prior(self):
        w=self.t.read(9,0);w.update({1:.7,2:.1,3:.1,4:.1})
        self.t.discover([5,6],0)
        self.assertAlmostEqual(w[1],.7*.92)
        self.assertAlmostEqual(w[5],.04)
        self.assertAlmostEqual(sum(w.values()),1)

    def test_lazy_aging(self):
        w=self.t.read(9,0);w.update({1:1.,2:0.,3:0.,4:0.})
        self.t.read(9,8)
        self.assertAlmostEqual(w[1],.25+.75/math.e)
        self.assertAlmostEqual(sum(w.values()),1)

    def test_full_suffix_learning_and_alpha(self):
        p=Packet.originate(0,9,gen=7);p.advance(1);p.advance(2);p.advance(3)
        t=LearningTable();t.discover([2,4,5,6],0)
        learned=t.learn(p,0)
        self.assertEqual(learned,[2,1,0])
        for target,h in [(2,1),(1,2),(0,3)]:
            alpha=.52+.33/h
            self.assertAlmostEqual(t.read(target,0)[2],(1-alpha)/4+alpha)
            self.assertGreater(t.read(target,0)[2],.51)
        self.assertNotIn(9,t.weights)

    def test_dedup_per_target_direction(self):
        p=Packet.originate(0,9,gen=7);p.advance(1);p.advance(2)
        self.assertTrue(self.t.learn(p,0));w=dict(self.t.read(0,0))
        self.assertEqual(self.t.learn(p,0),[]);self.assertEqual(w,self.t.read(0,0))
        p.srh.flags='ACK';self.assertTrue(self.t.learn(p,0))

    def test_origin_only(self):
        t=LearningTable(origin_only=True);p=Packet.originate(0,9);p.advance(1);p.advance(2)
        self.assertEqual(t.learn(p,0),[0]);self.assertNotIn(1,t.weights)

    def test_small_step_differs(self):
        t=LearningTable(small_step=True);t.discover(range(1,11),0)
        p=Packet.originate(0,9);p.advance(1);p.advance(2)
        t.learn(p,0)
        self.assertLess(t.read(1,0)[1],.51)

    def test_removal_and_repair_clear(self):
        self.t.read(9,0);self.t.remove(4,0)
        self.assertAlmostEqual(sum(self.t.read(9,0).values()),1)
        self.t.repair.add(0)
        p=Packet.originate(0,9);p.advance(1);p.advance(2)
        self.t.learn(p,0);self.assertNotIn(0,self.t.repair)

    def test_loop_filter_and_strict_gate(self):
        p=Packet.originate(1,9);p.advance(2)
        self.assertNotIn(1,self.t.candidates(p,0));self.assertNotIn(2,self.t.candidates(p,0))
        w=self.t.read(9,0);w.update({1:.51,2:.2,3:.2,4:.09})
        self.assertFalse(self.t.confident(9,[1,2,3,4],0))
        w[1]=.52;w[4]=.08
        self.assertTrue(self.t.confident(9,[1,2,3,4],0))
        self.t.repair.add(9);self.assertFalse(self.t.confident(9,[1],0))

class WorkflowTests(unittest.TestCase):
    def test_clone_budget_and_distinct_branches(self):
        s=fixture();r=s.routers[1]
        p=Packet.originate(1,3,budget=2);r.forward(p)
        queued=[q[0][0] for (u,v),q in s.queues.items() if u==1 and q]
        self.assertEqual(len(queued),2)
        self.assertEqual(len({p.dst for p in queued}),2)
        self.assertTrue(all(p.srh.tag_split_budget==1 for p in queued))

    def test_confident_explore_preserves_budget(self):
        s=fixture();r=s.routers[1];w=r.table.read(3,0)
        for v in w:w[v]=1. if v==2 else 0.
        p=Packet.originate(0,3,budget=2);p.advance(1);r.forward(p)
        self.assertEqual(s.queues[1,2][0][0].srh.tag_split_budget,2)
        self.assertEqual(s.stats['clone_operations'],0)

    def test_no_clone_ablation(self):
        s=fixture('INC-SRv6-NoClone');s.routers[1].explore(3)
        self.assertEqual(sum(bool(q) for q in s.queues.values()),1)
        self.assertEqual(s.stats['clone_operations'],0)

    def test_convergence_learns_before_suppression(self):
        s=fixture();p=Packet.originate(0,3,gen=77);p.advance(1)
        r=s.routers[1];r.forwarded.add(77);r.receive(0,p)
        self.assertIn(0,r.table.weights)
        self.assertEqual(s.stats['convergent_explorations'],1)

    def test_cooldown_and_bypass(self):
        s=fixture();r=s.routers[1]
        r.explore(3);r.explore(3)
        self.assertEqual(s.stats['explorations_originated'],1)
        r.explore(3,bypass=True)
        self.assertEqual(s.stats['explorations_originated'],2)

    def test_source_buffer_ack_release_and_delivery(self):
        s=fixture();p=Packet.originate(1,3,'DATA',gen=s.gen(),payload=512,data_id=7)
        s.routers[1].data(p);self.assertEqual(len(s.routers[1].pending[3]),1)
        drain(s)
        self.assertIn(7,s.delivered)
        self.assertEqual(s.routers[1].pending[3],[])

    def test_immediate_link_failure_restores_pointer(self):
        s=fixture();r=s.routers[1]
        p=Packet.originate(0,3,'DATA',gen=s.gen(),payload=512);p.advance(1)
        w=r.table.read(3,0)
        for v in w:w[v]=1. if v==2 else 0.
        s.geometry(False,1,2)
        r.forward(p)
        self.assertNotIn(2,r.table.neighbors)
        self.assertIn(3,r.table.repair)
        self.assertGreater(s.stats['fast_failovers'],0)
        self.assertGreater(s.stats['explorations_originated'],0)
        data=[pkt for q in s.queues.values() for pkt,rollback in q if pkt.srh.flags=='DATA']
        self.assertEqual(data, [p])
        self.assertEqual(r.pending[3], [])
        self.assertEqual(p.srh.suffix,[4,1,0])
        self.assertEqual(p.hop_limit,14)

    def test_dequeue_link_check(self):
        s=fixture();r=s.routers[0]
        p=Packet.originate(0,3,'DATA',gen=s.gen(),payload=512)
        r.table.read(3,0);r.forward(p)
        s.geometry(False,0,1);drain(s,.001)
        self.assertGreater(s.stats['egress_unreachable'],0)
        self.assertNotIn(1,r.table.neighbors)

    def test_no_fast_failover_waits_for_timeout(self):
        s=fixture('INC-SRv6-NoFastFailover');s.geometry(False,0,1)
        p=Packet.originate(0,3,'DATA');s.routers[0].forward(p)
        self.assertIn(1,s.routers[0].table.neighbors)
        self.assertEqual(s.stats['fast_failovers'],0)
        s.now=3.21;s.routers[0].housekeeping()
        self.assertNotIn(1,s.routers[0].table.neighbors)

    def test_fifo_serialization_and_control_accounting(self):
        s=fixture();s.routers[1].receive=lambda u,p:None
        p=s.routers[0].control(1,'HELLO');s.prepare_wire(p);size=p.wire_bytes()
        s.send(0,1,p);s.send(0,1,p.clone())
        drain(s,.000021)
        self.assertEqual(s.stats['control_tx_packets'],1)
        drain(s,.001)
        self.assertEqual(s.stats['control_tx_packets'],2)
        self.assertEqual(s.stats['control_tx_bytes'],size*2)

    def test_queue_bound(self):
        s=fixture()
        for _ in range(130):s.send(0,1,s.routers[0].control(1,'HELLO'))
        self.assertEqual(len(s.queues[0,1]),128)
        self.assertEqual(s.drops['queue_full'],2)

    def test_protocols_end_to_end_on_small_network(self):
        for name in PROTOCOLS:
            with self.subTest(protocol=name):
                t=FixtureTopology();t.flows=[(0,3,2.1)]
                s=Simulation(t,name,duration=4,drain=1)
                result=s.run()
                self.assertGreater(result['generated'],0)
                self.assertGreater(result['delivered'],0)
                self.assertGreater(result['control_packets'],0)

class GeometryTests(unittest.TestCase):
    def test_exact_contact_and_speed_bounds(self):
        t=Topology(1001,'S3_HighSpeed_35mps',n=12)
        for legs in t.legs:
            for a,b,p,v in legs:self.assertTrue(30-1e-8<=math.sqrt(sum(x*x for x in v))<=40+1e-8)
        for (u,v),spans in t.intervals.items():
            for a,b in spans:
                self.assertLessEqual(t.distance(u,v,(a+b)/2),220+1e-7)
                if a>1e-7:self.assertAlmostEqual(t.distance(u,v,a),220,places=5)
                if b<50-1e-7:self.assertAlmostEqual(t.distance(u,v,b),220,places=5)

    def test_analytic_crossing(self):
        t=object.__new__(Topology);t.radius=1
        t.legs=[[(0,10,(0,0,0),(0,0,0))],[(0,10,(-5,0,0),(1,0,0))]]
        self.assertEqual(t._contacts(0,1),[(4.,6.)])

    def test_fault_counts_and_determinism(self):
        a=Topology(1001,'S9_RepeatedChurn_20pct')
        b=Topology(1001,'S9_RepeatedChurn_20pct')
        self.assertEqual(a.events,b.events);self.assertEqual(a.flows,b.flows)
        self.assertEqual(len(a.failures),240)
        self.assertEqual(sum(not up for t,up,u in a.failures),120)


class CloneTreeTests(unittest.TestCase):
    def test_two_split_budget_bounds_generation_to_four_leaves(self):
        class Tree(FixtureTopology):
            n=31
            intervals={(u,v):[(0,50)] for u in range(15) for v in (2*u+1,2*u+2)}
            events=[(0,True,u,v) for u,v in intervals]
        s=Simulation(Tree())
        for _,_,u,v in s.topology.events:s.geometry(True,u,v)
        for u,r in enumerate(s.routers):r.table.discover(s.graph[u],0)
        leaves=[]
        def capture(u,v,p,rollback=None):
            if v>=15:leaves.append(p)
            else:s.routers[v].receive(u,p)
        s.send=capture
        # An unreachable target keeps confidence at its prior throughout.
        s.routers[0].forward(Packet.originate(0,99,gen=42,budget=2))
        self.assertEqual(len(leaves),4)
        self.assertEqual(s.stats['clone_operations'],3)
        self.assertTrue(all(p.srh.tag_split_budget==0 for p in leaves))

class BaselineTests(unittest.TestCase):
    def test_ospf_lfa_uses_remaining_neighbor(self):
        s=fixture('OSPF-SRv6');r=s.routers[1]
        for u in range(s.n):r.database[u]=(tuple(s.graph[u]),0.)
        s.geometry(False,1,2)
        p=Packet.routed([0,1,2,3],'DATA',payload=512)
        p.srh.segments_left=2;p.dst=1
        r.source_forward(p)
        self.assertEqual(s.stats['lfa_repairs'],1)
        self.assertTrue(s.queues[1,4])
        self.assertEqual(s.queues[1,4][0][0].srh.segment_list,[3,4,1])

    def test_olsr_selected_copy_relays_after_unselected_copy(self):
        s=fixture('OLSR-L3');r=s.routers[1]
        meta={'origin':0,'seq':9,'adj':(1,),'born':0.,'relays':()}
        p=r.control(1,'TC',meta)
        r.receive(0,p)
        self.assertNotIn((0,9),r.flood_seen)
        p.meta=dict(meta,relays=(1,));r.receive(0,p)
        self.assertIn((0,9),r.flood_seen)
        count=sum(len(q) for q in s.queues.values());r.receive(0,p)
        self.assertEqual(sum(len(q) for q in s.queues.values()),count)

    def test_lsa_outdated_advertisement_ignored(self):
        s=fixture('OSPF-SRv6');r=s.routers[0]
        self.assertTrue(r.install({'origin':1,'seq':3,'adj':(0,2),'born':0}))
        self.assertFalse(r.install({'origin':1,'seq':2,'adj':(),'born':0}))
        self.assertEqual(r.database[1][0],(0,2))

    def test_aodv_reply_installs_route_and_flushes_pending(self):
        s=fixture('AODV-L3');r=s.routers[0]
        p=Packet.originate(0,3,'DATA',payload=512,data_id=44)
        r.data(p);self.assertEqual(len(r.pending[3]),1)
        drain(s)
        self.assertEqual(r.routes[3],1)
        self.assertIn(44,s.delivered)

    def test_aodv_failure_invalidates_route_and_sends_error(self):
        s=fixture('AODV-L3');r=s.routers[1]
        r.routes[3]=2;r.route_expiry[3]=10
        r.precursors[3].add(0)
        s.geometry(False,1,2)
        p=Packet.originate(1,3,'DATA');r.data(p)
        self.assertNotIn(3,r.routes)
        self.assertTrue(any(p.srh.flags=='RERR' for q in s.queues.values() for p,_ in q))

    def test_q_update_matches_single_hop_equation(self):
        s=fixture('Q-Routing-L3');r=s.routers[1]
        p=r.control(1,'QFEEDBACK',{'target':3,'delay':.002,'estimate':.004})
        r.receive(2,p)
        self.assertAlmostEqual(r.q[3][2],.7*.01+.3*(.002+.004))

    def test_ant_pheromone_reinforcement_and_diffusion(self):
        s=fixture('AntHocNet-L3');r=s.routers[1]
        r.install(3,2,2)
        self.assertAlmostEqual(r.pheromone[3][2],.15)
        p=r.control(1,'DIFFUSE',{'hints':{3:.8}})
        r.receive(4,p)
        self.assertAlmostEqual(r.pheromone[3][4],.04)


class AuditRegressionTests(unittest.TestCase):
    def branch(self, path, gen=77, mode='EXPLORE'):
        p=Packet.routed(path,mode,gen)
        p.srh.segments_left=0;p.dst=path[-1]
        return p

    def test_first_generation_branch_and_shorter_confident_route(self):
        t=LearningTable();t.discover([1,2,3,4],0)
        short=self.branch([9,1,0]);long=self.branch([9,8,7,6,5,10,11,12,13,14,15,16,17,2,0])
        t.learn(short,0);before=dict(t.read(9,0))
        t.learn(long,0)
        self.assertEqual(before,t.read(9,0))
        self.assertEqual(t.hop_dist[9,1],2)
        long.srh.tag_gen_id=78;t.learn(long,0)
        self.assertEqual(before,t.read(9,0))
        self.assertEqual(t.hop_dist[9,2],14)
        t.repair.add(9);long.srh.tag_gen_id=79;t.learn(long,0)
        self.assertGreater(t.read(9,0)[2],.51)
        self.assertNotIn(9,t.repair)

    def test_destination_ack_once_but_all_branches_learn(self):
        s=fixture();r=s.routers[3];sent=[]
        s.send=lambda u,v,p,rollback=None:sent.append(p)
        r.receive(2,self.branch([0,1,2,3]))
        r.receive(4,self.branch([0,4,3]))
        self.assertEqual(sum(p.srh.flags=='ACK' for p in sent),1)
        self.assertIn(4,r.table.weights)
        r.receive(4,self.branch([0,4,3],78))
        self.assertEqual(sum(p.srh.flags=='ACK' for p in sent),2)

    def test_data_suffix_learning_and_active_refresh(self):
        s=fixture();r=s.routers[1]
        w=r.table.read(3,0)
        for v in w:w[v]=.8 if v==2 else .1
        s.send=lambda *args:None
        for step in range(1,201):
            s.now=step*.1
            p=Packet.originate(0,3,'DATA',gen=step);p.advance(1)
            r.receive(0,p)
            self.assertEqual(r.table.last[3],s.now)
        self.assertGreater(r.table.read(3,s.now)[2],.51)
        self.assertIn(0,r.table.weights)
        self.assertEqual(s.stats['explorations_originated'],0)

    def test_neighbor_prior_preserves_margin_and_uniform_unconfident(self):
        for weight in (.55,.7,.52):
            t=LearningTable();t.discover(range(11),0)
            w=t.read(99,0)
            for v in w:w[v]=weight if v==0 else (1-weight)/10
            t.discover([11,12],0)
            self.assertGreater(w[0],.51)
            self.assertGreaterEqual(w[0],min(weight,.53)-1e-12)
            self.assertAlmostEqual(sum(w.values()),1)
        t=LearningTable();t.discover([1,2],0);w=t.read(99,0)
        t.discover([3,4],0)
        self.assertEqual(w,{1:.25,2:.25,3:.25,4:.25})

    def test_relay_and_source_probe_cooldowns(self):
        for source,expected in ((0,2),(1,6)):
            s=fixture();r=s.routers[1];s.send=lambda *args:None
            for i in range(6):
                s.now=i*.051
                p=Packet.originate(source,3,'DATA',gen=100+i)
                if source!=1:p.advance(1)
                r.forward(p)
            self.assertEqual(s.stats['explorations_originated'],expected)

    def test_multicast_once_delivers_all_and_copies_are_isolated(self):
        s=fixture();received=[]
        for v in (0,2,4):
            s.routers[v].receive=lambda u,p,v=v:received.append((v,p))
        s.routers[1].beacon();drain(s,.01)
        self.assertEqual(s.stats['control_tx_packets'],1)
        self.assertEqual({v for v,p in received},{0,2,4})
        self.assertEqual(s.stats['control_tx_bytes'],40+4*3)
        received[0][1].meta['changed']=True
        self.assertNotIn('changed',received[1][1].meta)

    def test_multicast_rechecks_sender_and_inflight_links(self):
        s=fixture();received=[]
        for r in s.routers:r.receive=lambda u,p:received.append(p)
        s.routers[1].beacon();s.up[1]=False;drain(s)
        self.assertEqual(s.stats['control_tx_packets'],0)
        self.assertEqual(received,[])
        s=fixture();s.routers[1].beacon();drain(s,.000021)
        s.geometry(False,1,2);drain(s)
        self.assertEqual(s.drops['inflight_link_down'],1)

    def test_rreq_and_lsa_are_single_multicast(self):
        for protocol in ('AODV-L3','OSPF-SRv6','OLSR-L3'):
            s=fixture(protocol);r=s.routers[1]
            if protocol=='AODV-L3':r.request(3)
            else:
                r.flood({'origin':1,'seq':1,'adj':(0,2,4),'born':0},None)
                r.flush_flood()
            self.assertEqual(sum(len(q) for q in s.queues.values()),1)
            self.assertIn((1,None),s.queues)

    def test_spf_batches_and_all_destinations_share_tree(self):
        s=fixture('OSPF-SRv6');r=s.routers[0]
        for u in range(s.n):r.install({'origin':u,'seq':1,'adj':tuple(s.graph[u]),'born':0})
        self.assertEqual(r.path(3),[0,1,2,3])
        builds=s.stats['spf_tree_builds']
        for seq in range(2,20):
            r.install({'origin':1,'seq':seq,'adj':(0,4),'born':0})
            r.path(4);r.path(3)
        self.assertEqual(s.stats['spf_tree_builds'],builds)
        s.now=.999;self.assertEqual(r.path(3),[0,1,2,3])
        s.now=1.;self.assertEqual(r.path(3),[0,1,4,3])
        self.assertEqual(s.stats['spf_tree_builds'],builds+1)

    def test_faults_exclude_all_endpoints_and_preserve_counts(self):
        from inc_srv6.topology import SCENARIOS
        for scenario,(_,_,fraction,kind) in SCENARIOS.items():
            if not fraction:continue
            t=Topology(1001,scenario)
            endpoints={v for a,b,_ in t.flows for v in (a,b)}
            self.assertTrue(all(u not in endpoints for _,_,u in t.failures))
            for time in {t for t,up,u in t.failures if not up}:
                self.assertEqual(sum(t0==time and not up for t0,up,u in t.failures),round(t.n*fraction))

    def test_protocol_specific_data_wire_bytes(self):
        for protocol in PROTOCOLS:
            s=fixture(protocol)
            p=Packet.originate(0,3,'DATA',payload=512);p.advance(1)
            s.send(0,1,p);drain(s,.000021)
            sr=protocol.startswith('INC-SRv6') or protocol=='OSPF-SRv6'
            self.assertEqual(s.stats['data_tx_bytes'],(572 if protocol.endswith('uSID') else 608) if sr else 552)
        p=Packet.originate(0,9,'DATA',payload=512)
        for v in (1,2,3):
            p.advance(v)
            self.assertEqual(p.wire_bytes(),560+16*sum(x is not None for x in p.srh.segment_list))

    def test_idle_route_ages_after_activity_stops(self):
        t=LearningTable();t.discover([1,2,3],0)
        t.read(9,0).update({1:.8,2:.1,3:.1})
        t.active[9]=0
        self.assertAlmostEqual(t.read(9,.2)[1],.8)
        self.assertLess(t.read(9,8.25)[1],.51)

    def test_lsa_batch_charges_all_records_and_waits_ten_ms(self):
        s=fixture('OSPF-SRv6');r=s.routers[1]
        for origin in (0,2):
            r.flood({'origin':origin,'seq':1,'adj':(1,3),'born':0},None)
        self.assertFalse(s.queues)
        drain(s,.009);self.assertEqual(s.stats['control_tx_packets'],0)
        drain(s,.010021)
        self.assertEqual(s.stats['control_tx_packets'],1)
        self.assertEqual(s.stats['control_tx_bytes'],40+2*(12+4*2))

    def test_lfa_neighbor_queries_share_reverse_trees(self):
        s=fixture('OSPF-SRv6');r=s.routers[1]
        for u in range(s.n):r.database[u]=(tuple(s.graph[u]),0)
        self.assertEqual(r.path(3,2,1),[2,3])
        self.assertEqual(r.path(3,4,1),[4,3])
        self.assertEqual(s.stats['spf_tree_builds'],1)
        self.assertEqual(r.path(1,2),[2,1])
        self.assertEqual(r.path(1,4),[4,1])
        self.assertEqual(s.stats['spf_tree_builds'],2)

    def test_removed_neighbor_discards_hop_distance(self):
        t=LearningTable();t.discover([1,2],0)
        t.hop_dist[9,1]=2;t.hop_dist[9,2]=3
        t.remove(1,0)
        self.assertNotIn((9,1),t.hop_dist)
        self.assertEqual(t.hop_dist[9,2],3)

class SecondAuditTests(unittest.TestCase):
    def test_explore_failure_keeps_generation_and_disables_cloning(self):
        s=fixture();r=s.routers[1];sent=[]
        p=Packet.originate(0,3,gen=99);p.advance(1)
        rollback=(p.srh.segment_list[:],p.srh.segments_left,p.dst,p.hop_limit)
        p.advance(2)
        s.send=lambda u,v,p,rollback=None:sent.append((v,p,rollback))
        r.unreachable(2,p,rollback)
        self.assertEqual(len(sent),1)
        self.assertEqual(sent[0][0],4)
        self.assertEqual(sent[0][1].srh.tag_gen_id,99)
        self.assertEqual(sent[0][1].srh.tag_split_budget,0)
        self.assertEqual(s.stats['explorations_originated'],0)
        r.unreachable(4,p,sent[0][2])
        self.assertEqual(len(sent),1)
        self.assertEqual(s.stats['explorations_originated'],0)
        self.assertEqual(s.drops['failover_no_candidate'],1)

    def test_explore_round_robin_covers_neighbors(self):
        for confident in (False, True):
            for budget in (0, 2):
                with self.subTest(confident=confident,budget=budget):
                    s=fixture();r=s.routers[1];sent=[]
                    s.send=lambda u,v,p,rollback=None:sent.append(v)
                    # Sources explore every direction, with the
                    # least-probed count taking priority over learned weight.
                    r.table.read(3,0).update({0:.8,2:.1,4:.1} if confident else {0:1/3,2:1/3,4:1/3})
                    for _ in range(6):
                        p=Packet.originate(1,3,gen=s.gen(),budget=budget)
                        candidates=r.table.candidates(p,0)
                        ranked=r.choose_explore(candidates,3)
                        self.assertEqual(set(ranked),set(candidates))
                        self.assertEqual(r.probe_counts[3,ranked[0]],
                                         min(r.probe_counts[3,v] for v in candidates))
                        r.forward(p)
                    width=2 if budget else 1
                    self.assertEqual(len(sent),6*width)
                    self.assertEqual(set(sent[:3*width]),{0,2,4})
                    self.assertEqual([r.probe_counts[3,v] for v in (0,2,4)], [2*width]*3)
                    self.assertEqual(s.stats['clone_operations'],6 if budget else 0)

    def test_explore_equal_weights_use_seeded_random_ties(self):
        orders=[]
        for _ in range(2):
            s=fixture();r=s.routers[1]
            orders.append([r.choose_explore([0,2,4],3) for _ in range(12)])
        self.assertEqual(orders[0],orders[1])
        self.assertGreater(len({tuple(order) for order in orders[0]}),1)

    def test_source_strict_gate_and_relay_best_effort(self):
        for protocol in ('INC-SRv6','INC-SRv6-SmallStep'):
            for entry in ('data','forward'):
                for weight in (.4,.51,.52):
                    with self.subTest(protocol=protocol,entry=entry,weight=weight):
                        s=fixture(protocol);r=s.routers[1];sent=[]
                        s.send=lambda u,v,p,rollback=None:sent.append((v,p))
                        r.table.read(3,0).update({0:(1-weight)/2,2:weight,4:(1-weight)/2})
                        r.table.hop_dist[3,2]=2
                        p=Packet.originate(1,3,'DATA',gen=s.gen())
                        getattr(r,entry)(p)
                        data=[(v,q) for v,q in sent if q.srh.flags=='DATA']
                        self.assertEqual(data,[(2,p)] if weight>.51 else [])
                        self.assertEqual(r.pending[3],[] if weight>.51 else [p])
                        self.assertEqual(s.stats['explorations_originated'],0 if weight>.51 else 1)
            s=fixture(protocol);r=s.routers[1];sent=[]
            s.send=lambda u,v,p,rollback=None:sent.append((v,p))
            r.table.read(3,0).update({0:.3,2:.4,4:.3})
            r.table.repair.add(3)
            for i in range(2):
                p=Packet.originate(0,3,'DATA',gen=s.gen());p.advance(1);r.forward(p)
                self.assertIn((2,p),sent)
            self.assertFalse(r.pending[3])
            self.assertEqual(s.stats['explorations_originated'],1)
            self.assertNotIn(3,r.table.active)

    def test_source_retry_preserves_gate_and_bypasses_cooldown(self):
        s=fixture('INC-SRv6-SmallStep');r=s.routers[1];sent=[]
        s.send=lambda u,v,p,rollback=None:sent.append((v,p))
        r.table.read(3,0).update({0:.3,2:.4,4:.3})
        r.table.hop_dist[3,2]=2
        r.cooldown[3]=s.now
        p=Packet.originate(1,3,'DATA',gen=s.gen())
        r.forward(p,retry=True)
        self.assertEqual(r.pending[3],[p])
        self.assertFalse([q for _,q in sent if q.srh.flags=='DATA'])
        self.assertEqual(s.stats['explorations_originated'],1)
        self.assertEqual(p.srh.suffix,[1])

    def test_no_candidate_buffers_only_source_data(self):
        for mode in ('DATA','EXPLORE'):
            for source in (0,1):
                s=fixture();r=s.routers[1];r.table.neighbors.clear()
                p=Packet.originate(source,3,mode,gen=s.gen())
                if source==0:p.advance(1)
                r.forward(p)
                buffered=mode=='DATA' and source==1
                self.assertEqual(r.pending[3],[p] if buffered else [])
                self.assertEqual(s.drops['no_candidate'],0 if buffered else 1)

    def test_all_pending_queues_bound_expire_on_tick_and_release(self):
        for protocol in ('INC-SRv6','INC-SRv6-SmallStep','AODV-L3'):
            for node in (0,1):
                with self.subTest(protocol=protocol,node=node):
                    s=fixture(protocol);r=s.routers[node];s.send=lambda *a:None
                    for i in range(65):r.enqueue(Packet.originate(node,3,'DATA',data_id=i))
                    self.assertEqual(len(r.pending[3]),64)
                    self.assertEqual(r.pending[3][0].data_id,1)
                    self.assertEqual(s.drops['pending_overflow'],1)
                    s.now=1.;r.expire_pending(3)
                    self.assertEqual(len(r.pending[3]),64)
                    s.now=1.001;r.tick()
                    self.assertFalse(r.pending[3])
                    self.assertEqual(s.drops['pending_timeout'],64)
                    # A late ACK/RREP must not resurrect an expired payload.
                    r.pending[3]=[Packet.originate(node,3,'DATA',born=0)]
                    if protocol.startswith('INC'):r.release()
                    else:r.install(3,1 if node==0 else 2,2)
                    self.assertFalse(r.pending[3])
                    self.assertEqual(s.drops['pending_timeout'],65)

    def test_aodv_data_ignores_suffix_and_uses_only_hop_limit(self):
        s=fixture('AODV-L3');r=s.routers[1];sent=[]
        r.routes[3]=0;r.route_expiry[3]=10
        r.table.candidates=lambda *a: (_ for _ in ()).throw(AssertionError('SRH lookup'))
        s.send=lambda u,v,p,rollback=None:sent.append((v,p))
        p=Packet.originate(0,3,'DATA');p.advance(1)
        segments=p.srh.segment_list[:];sl=p.srh.segments_left
        r.data(p)
        self.assertEqual(sent[0][0],0)
        self.assertEqual(p.srh.segment_list,segments)
        self.assertEqual(p.srh.segments_left,sl)
        self.assertEqual(p.hop_limit,14)
        p.hop_limit=0;r.data(p)
        self.assertEqual(s.drops['hop_limit'],1)

    def test_aodv_request_scalar_reverse_and_reply_drop(self):
        s=fixture('AODV-L3');r=s.routers[1];sent=[]
        s.multicast=lambda u,p:sent.append(p)
        m={'origin':0,'target':3,'gen':90,'hops':0}
        r.receive(0,r.control(1,'RREQ',m,90))
        r.receive(4,r.control(1,'RREQ',m,90))
        self.assertEqual(r.reverse_routes[0],0)
        self.assertEqual(len(sent),1)
        self.assertNotIn('path',sent[0].meta)
        for broken in (None,0):
            r.reverse_routes.clear()
            if broken is not None:
                r.reverse_routes[0]=0;s.geometry(False,1,0)
            reply=r.control(1,'RREP',{'origin':0,'target':3,'hops':1})
            r.receive(2,reply)
        self.assertEqual(s.drops['rrep_reverse_unreachable'],2)
        self.assertNotIn(3,r.routes)

    def test_aodv_relay_error_reaches_source_without_relay_request(self):
        s=fixture('AODV-L3');source=s.routers[0];relay=s.routers[1]
        source.routes[3]=1;source.route_expiry[3]=10;source.local_destinations.add(3)
        relay.routes[3]=2;relay.route_expiry[3]=10;relay.precursors[3].add(0)
        requests=[]
        source.request=lambda d:requests.append((0,d))
        relay.request=lambda d:requests.append((1,d))
        s.geometry(False,1,2)
        relay.data(Packet.originate(0,3,'DATA'))
        self.assertNotIn(3,relay.routes)
        self.assertEqual(requests,[])
        drain(s)
        self.assertEqual(requests,[(0,3)])
        self.assertNotIn(3,source.routes)

    def test_aodv_reply_hop_limit_bounds_transient_reverse_loops(self):
        s=fixture('AODV-L3');r=s.routers[1]
        r.reverse_routes[0]=0
        p=r.control(1,'RREP',{'origin':0,'target':3,'hops':1})
        p.hop_limit=0
        r.reply_forward(p)
        self.assertEqual(s.drops['hop_limit'],1)
        self.assertFalse(s.queues)

    def test_lfa_build_count_independent_of_alternates(self):
        s=fixture('OSPF-SRv6');r=s.routers[1]
        for u in range(s.n):r.database[u]=(tuple(s.graph[u]),0.)
        r.path(3)
        s.geometry(False,1,2)
        p=Packet.routed([0,1,2,3],'DATA');p.srh.segments_left=2;p.dst=1
        r.source_forward(p)
        self.assertEqual(s.stats['lfa_repairs'],1)
        self.assertEqual(s.stats['spf_tree_builds'],2)

if __name__=='__main__':unittest.main()
