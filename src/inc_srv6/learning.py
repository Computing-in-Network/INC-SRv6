"""Stage 1 suffix learning, normalized priors and lazy aging."""
import math

class LearningTable:
    def __init__(self, theta=.51, alpha0=.85, tau=8., origin_only=False, small_step=False):
        self.neighbors = {}
        self.weights = {}
        self.last = {}
        self.active = {}
        self.seen = set()
        self.repair = set()
        self.hop_dist = {}
        self.theta, self.alpha0, self.tau = theta, alpha0, tau
        self.origin_only, self.small_step = origin_only, small_step

    def discover(self, nodes, now):
        nodes = set(nodes)
        added = nodes - self.neighbors.keys()
        # Age using the old membership before changing the prior.
        if added:
            for d in self.weights:
                self.read(d, now)
            old = len(self.neighbors)
            total = old + len(added)
            for d, w in self.weights.items():
                best = max(w.values(), default=0.)
                share = len(added) / total
                if best > self.theta and d not in self.repair:
                    # Preserve the confidence margin; a weak confident route
                    # can admit zero prior mass until it is reinforced.
                    share = min(share, .08, max(0., 1-(self.theta+.02)/best))
                for v in w:
                    w[v] *= 1-share
                w.update({v: share/len(added) for v in added})
        for v in nodes:
            self.neighbors[v] = now

    def remove(self, node, now):
        if node not in self.neighbors:
            return
        for d in self.weights:
            self.read(d, now)
        del self.neighbors[node]
        self.hop_dist = {key:h for key,h in self.hop_dist.items() if key[1] != node}
        for w in self.weights.values():
            w.pop(node, None)
            total = sum(w.values())
            if w:
                for v in w:
                    w[v] = w[v]/total if total else 1/len(w)

    def read(self, dest, now):
        m = len(self.neighbors)
        if dest not in self.weights:
            self.weights[dest] = {v: 1/m for v in self.neighbors} if m else {}
            self.last[dest] = now
        w = self.weights[dest]
        if m:
            elapsed = max(0., now-max(self.last[dest], self.active.get(dest, -10.)+.25))
            decay = math.exp(-elapsed/self.tau)
            for v in w:
                w[v] = 1/m + (w[v]-1/m)*decay
        self.last[dest] = now
        return w

    def learn(self, packet, now):
        s = packet.srh
        if s.segments_left == s.last_entry:
            return []
        upstream = s.segment_list[s.segments_left+1]
        self.discover([upstream], now)
        indices = [s.last_entry] if self.origin_only else range(s.segments_left+1, s.last_entry+1)
        learned = []
        for m in indices:
            target, h = s.segment_list[m], m-s.segments_left
            key = (s.tag_gen_id, s.flags, target)
            if key in self.seen:
                continue
            self.seen.add(key)
            alpha = .35/h if self.small_step else min(self.alpha0, .52+max(0., self.alpha0-.52)/h)
            w = self.read(target, now)
            best = max(w, key=w.get, default=None)
            previous_hops = self.hop_dist.get((target, best), float('inf'))
            self.hop_dist[target, upstream] = h
            if (target not in self.repair and best is not None and w[best] > self.theta
                    and previous_hops < h):
                if best == upstream:
                    self.hop_dist[target, upstream] = previous_hops
                continue
            for v in w:
                w[v] = (1-alpha)*w[v] + alpha*(v == upstream)
            if w.get(upstream, 0) > self.theta:
                self.repair.discard(target)
            learned.append(target)
        return learned

    def candidates(self, packet, now):
        w = self.read(packet.srh.target, now)
        visited = set(packet.srh.suffix)
        return sorted((v for v in self.neighbors if v not in visited), key=lambda v: (-w[v], v))

    def confident(self, dest, candidates, now):
        w = self.read(dest, now)
        return bool(candidates) and dest not in self.repair and max(w[v] for v in candidates) > self.theta

    def learned_backup(self, dest, candidates, now):
        """Only reinforced, above-prior neighbors may carry unconfident DATA."""
        w = self.read(dest, now)
        prior = 1.0 / max(1, len(self.neighbors))
        return next((v for v in candidates
                     if (dest, v) in self.hop_dist and w[v] > prior), None)
