"""SRH representation and pointer operations; SIDs are integer node identifiers."""
from dataclasses import dataclass, field

@dataclass
class SRH:
    segment_list: list
    segments_left: int
    flags: str = 'EXPLORE'
    tag_gen_id: int = 0
    tag_split_budget: int = 2
    routing_type: int = 4

    @property
    def last_entry(self):
        return len(self.segment_list) - 1

    @property
    def target(self):
        return self.segment_list[0]

    @property
    def suffix(self):
        return self.segment_list[self.segments_left:]

    def validate(self, da):
        assert self.routing_type == 4
        assert 0 <= self.segments_left <= self.last_entry
        assert self.segment_list[self.segments_left] == da
        assert self.segment_list[0] is not None
        assert self.segment_list[-1] is not None
        assert 0 <= self.tag_gen_id < 2**32
        assert 0 <= self.tag_split_budget <= 2

@dataclass
class Packet:
    src: int
    dst: int
    srh: SRH
    hop_limit: int = 16
    payload: int = 0
    data_id: int = -1
    born: float = 0.0
    meta: dict = field(default_factory=dict)

    @classmethod
    def originate(cls, source, target, mode='EXPLORE', gen=0, budget=2, max_hops=16, **kw):
        segments = [None] * (max_hops + 1)
        segments[0], segments[-1] = target, source
        return cls(source, source, SRH(segments, max_hops, mode, gen, budget), **kw)

    @classmethod
    def routed(cls, path, mode, gen=0, **kw):
        assert len(path) >= 2
        return cls(path[0], path[0], SRH(list(reversed(path)), len(path)-1, mode, gen, 0), **kw)

    def clone(self):
        s = self.srh
        return Packet(self.src,self.dst,
                      SRH(s.segment_list[:],s.segments_left,s.flags,s.tag_gen_id,
                          s.tag_split_budget,s.routing_type),
                      self.hop_limit,self.payload,self.data_id,self.born,self.meta.copy())

    def advance(self, next_hop):
        """Stage 3: direct compaction or decrement and dynamic SID write."""
        if self.hop_limit <= 0:
            raise ValueError('hop_limit')
        s = self.srh
        if next_hop == s.target:
            s.segment_list = [s.target] + s.suffix
            s.segments_left = 0
        else:
            if s.segments_left <= 1:
                raise ValueError('srh_sl_exhausted')
            s.segments_left -= 1
            s.segment_list[s.segments_left] = next_hop
        self.dst = next_hop
        self.hop_limit -= 1
        s.validate(self.dst)

    def ack(self):
        s = self.srh
        assert s.segments_left == 0
        segments = list(reversed(s.segment_list))
        return Packet(self.dst, segments[-2],
                      SRH(segments, len(segments)-2, 'ACK', s.tag_gen_id, 0),
                      hop_limit=len(segments)-1, meta=dict(self.meta))

    def ack_advance(self):
        assert self.srh.segments_left > 0
        if self.hop_limit <= 0:
            raise ValueError('hop_limit')
        self.srh.segments_left -= 1
        self.dst = self.srh.segment_list[self.srh.segments_left]
        self.hop_limit -= 1
        self.srh.validate(self.dst)

    def wire_bytes(self, stride=16):
        if self.meta.get('l3_only'):
            return 40 + self.payload + self.meta.get('body_bytes', 0)
        # Reserved None slots are local capacity, not serialized SIDs.
        active = sum(v is not None for v in self.srh.segment_list)
        return 40 + 8 + stride * active + self.payload + self.meta.get('body_bytes', 0)
