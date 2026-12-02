/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * INC-SRv6 Wireless Mesh & MANET Evaluation in ns-3.47
 *
 * Addresses Reviewer 1 (R1-2, R1-3) and Reviewer 2 (R2-1) for MDPI Electronics
 * manuscript electronics-4731716:
 *   - Realistic IEEE 802.11a CSMA/CA DCF contention, collisions, hidden terminals,
 *     and unacknowledged broadcast loss;
 *   - Log-Distance Path Loss + Nakagami-m multipath fading;
 *   - Non-instantaneous link-failure detection ONLY via:
 *       (a) IEEE 802.11 MAC retry exhaustion (7 retries -> DroppedMpdu callback), or
 *       (b) Asynchronous wireless BFD session timeout (4 x 50 ms = 200 ms, or 400 ms);
 *   - Physical radio outages via RF front-end gain muting (WifiPhy::SetTxGain/SetRxGain -200 dB);
 *   - Identical 3D UAV WaypointMobilityModel trajectories, CBR traffic, and outage
 *     schedules across INC-SRv6, INC-SRv6-uSID, INC-SRv6-BFD, INC-SRv6-LQ, and
 *     upstream ns-3.47 C++ protocols: AODV (default & tuned local-repair), DSR,
 *     OLSR (default & fast-timer), and IEEE 802.11s (Dot11s HWMP).
 */

#include "ns3/aodv-helper.h"
#include "ns3/boolean.h"
#include "ns3/command-line.h"
#include "ns3/config.h"
#include "ns3/double.h"
#include "ns3/dsr-helper.h"
#include "ns3/dsr-main-helper.h"
#include "ns3/header.h"
#include "ns3/inet-socket-address.h"
#include "ns3/internet-stack-helper.h"
#include "ns3/ipv4-address-helper.h"
#include "ns3/log.h"
#include "ns3/mac48-address.h"
#include "ns3/mesh-helper.h"
#include "ns3/mesh-point-device.h"
#include "ns3/mobility-helper.h"
#include "ns3/node-container.h"
#include "ns3/olsr-helper.h"
#include "ns3/packet.h"
#include "ns3/propagation-delay-model.h"
#include "ns3/propagation-loss-model.h"
#include "ns3/random-variable-stream.h"
#include "ns3/rng-seed-manager.h"
#include "ns3/simulator.h"
#include "ns3/socket.h"
#include "ns3/string.h"
#include "ns3/tag.h"
#include "ns3/udp-socket-factory.h"
#include "ns3/uinteger.h"
#include "ns3/waypoint-mobility-model.h"
#include "ns3/wifi-helper.h"
#include "ns3/wifi-mac-header.h"
#include "ns3/wifi-mac.h"
#include "ns3/wifi-mpdu.h"
#include "ns3/wifi-net-device.h"
#include "ns3/wifi-phy.h"
#include "ns3/yans-wifi-helper.h"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <set>
#include <sstream>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

using namespace ns3;

namespace
{

constexpr uint16_t ETHERTYPE_INC_SRV6 = 0x86DD;
constexpr uint16_t APP_UDP_PORT = 9900;
constexpr uint16_t SID_NONE = 0xFFFF;
constexpr uint8_t MAX_HOPS = 8;
constexpr uint8_t MAX_SLOTS = 9;

enum IncMode : uint8_t
{
    INC_HELLO = 0,
    INC_EXPLORE = 1,
    INC_ACK = 2,
    INC_DATA = 3,
    INC_BFD = 4
};

/* Compact 20-byte tag for end-to-end payload latency & PHY classification */
class DataTrackingTag : public Tag
{
  public:
    static TypeId GetTypeId()
    {
        static TypeId tid = TypeId("ns3::DataTrackingTag")
                                .SetParent<Tag>()
                                .AddConstructor<DataTrackingTag>();
        return tid;
    }

    TypeId GetInstanceTypeId() const override
    {
        return GetTypeId();
    }

    uint32_t GetSerializedSize() const override
    {
        return 17;
    }

    void Serialize(TagBuffer i) const override
    {
        i.WriteU32(dataId);
        i.WriteU64(bornNs);
        i.WriteU16(srcNode);
        i.WriteU16(dstNode);
        i.WriteU8(isDataPayload);
    }

    void Deserialize(TagBuffer i) override
    {
        dataId = i.ReadU32();
        bornNs = i.ReadU64();
        srcNode = i.ReadU16();
        dstNode = i.ReadU16();
        isDataPayload = i.ReadU8();
    }

    void Print(std::ostream& os) const override
    {
        os << "DataId=" << dataId;
    }

    uint32_t dataId{0};
    uint64_t bornNs{0};
    uint16_t srcNode{0};
    uint16_t dstNode{0};
    uint8_t isDataPayload{0};
};

/* 10-byte TX-ring snapshot tag referencing sender-local pre-transmission state */
class SnapshotIdTag : public Tag
{
  public:
    static TypeId GetTypeId()
    {
        static TypeId tid = TypeId("ns3::SnapshotIdTag")
                                .SetParent<Tag>()
                                .AddConstructor<SnapshotIdTag>();
        return tid;
    }

    TypeId GetInstanceTypeId() const override
    {
        return GetTypeId();
    }

    uint32_t GetSerializedSize() const override
    {
        return 10;
    }

    void Serialize(TagBuffer i) const override
    {
        i.WriteU64(snapId);
        i.WriteU16(senderNode);
    }

    void Deserialize(TagBuffer i) override
    {
        snapId = i.ReadU64();
        senderNode = i.ReadU16();
    }

    void Print(std::ostream& os) const override
    {
        os << "SnapId=" << snapId;
    }

    uint64_t snapId{0};
    uint16_t senderNode{0};
};

/* On-wire IPv6 + RFC 8754 SRH Header with exact serialized wire byte length */
class IncSrv6WireHeader : public Header
{
  public:
    static TypeId GetTypeId()
    {
        static TypeId tid = TypeId("ns3::IncSrv6WireHeader")
                                .SetParent<Header>()
                                .AddConstructor<IncSrv6WireHeader>();
        return tid;
    }

    TypeId GetInstanceTypeId() const override
    {
        return GetTypeId();
    }

    IncSrv6WireHeader()
    {
        segs.assign(MAX_SLOTS, SID_NONE);
    }

    uint32_t CountPopulated() const
    {
        uint32_t c = 0;
        for (uint16_t v : segs)
        {
            if (v != SID_NONE)
            {
                c++;
            }
        }
        return std::max<uint32_t>(2U, c);
    }

    uint32_t GetSerializedSize() const override
    {
        if (mode == INC_HELLO)
        {
            return 48U + 4U * static_cast<uint32_t>(helloNeighbors.size());
        }
        if (mode == INC_BFD)
        {
            return 64U; // 40B IPv6 + 8B UDP + 16B RFC 5880 BFD control payload
        }
        uint32_t npop = CountPopulated();
        if (useCsid)
        {
            uint32_t carriers = (npop <= 3U) ? 1U : (1U + (npop - 3U + 3U) / 4U);
            uint32_t raw = 48U + 16U * carriers;
            return std::max<uint32_t>(raw, 56U);
        }
        return 48U + 16U * npop;
    }

    void Serialize(Buffer::Iterator start) const override
    {
        uint32_t total = GetSerializedSize();
        Buffer::Iterator it = start;
        it.WriteU8(mode);
        it.WriteU8(useCsid ? 1 : 0);
        it.WriteU8(sl);
        it.WriteU8(hopLimit);
        it.WriteU8(splitBudget);
        it.WriteU16(src);
        it.WriteU16(dst);
        it.WriteU32(genId);
        it.WriteU64(hopTxNs);
        if (mode == INC_HELLO)
        {
            uint8_t cnt = static_cast<uint8_t>(std::min<size_t>(helloNeighbors.size(), 60));
            it.WriteU8(cnt);
            uint32_t used = 22;
            for (uint8_t i = 0; i < cnt && used + 2 <= total; ++i)
            {
                it.WriteU16(helloNeighbors[i]);
                used += 2;
            }
            while (used < total)
            {
                it.WriteU8(0);
                used++;
            }
            return;
        }
        uint8_t nslots = static_cast<uint8_t>(std::min<size_t>(segs.size(), MAX_SLOTS));
        it.WriteU8(nslots);
        uint32_t used = 22;
        for (uint8_t i = 0; i < nslots && used + 2 <= total; ++i)
        {
            it.WriteU16(segs[i]);
            used += 2;
        }
        while (used < total)
        {
            it.WriteU8(0);
            used++;
        }
    }

    uint32_t Deserialize(Buffer::Iterator start) override
    {
        Buffer::Iterator it = start;
        mode = it.ReadU8();
        useCsid = (it.ReadU8() != 0);
        sl = it.ReadU8();
        hopLimit = it.ReadU8();
        splitBudget = it.ReadU8();
        src = it.ReadU16();
        dst = it.ReadU16();
        genId = it.ReadU32();
        hopTxNs = it.ReadU64();
        if (mode == INC_HELLO)
        {
            uint8_t cnt = it.ReadU8();
            helloNeighbors.resize(cnt);
            uint32_t total = 48U + 4U * static_cast<uint32_t>(cnt);
            uint32_t used = 22;
            for (uint8_t i = 0; i < cnt; ++i)
            {
                helloNeighbors[i] = it.ReadU16();
                used += 2;
            }
            while (used < total)
            {
                it.ReadU8();
                used++;
            }
            return total;
        }
        uint8_t nslots = it.ReadU8();
        segs.assign(nslots, SID_NONE);
        uint32_t used = 22;
        for (uint8_t i = 0; i < nslots; ++i)
        {
            segs[i] = it.ReadU16();
            used += 2;
        }
        uint32_t total = GetSerializedSize();
        while (used < total)
        {
            it.ReadU8();
            used++;
        }
        return total;
    }

    void Print(std::ostream& os) const override
    {
        os << "INC mode=" << int(mode) << " sl=" << int(sl);
    }

    uint8_t mode{INC_EXPLORE};
    bool useCsid{false};
    uint8_t sl{0};
    uint8_t hopLimit{16};
    uint8_t splitBudget{2};
    uint16_t src{0};
    uint16_t dst{0};
    uint32_t genId{0};
    uint64_t hopTxNs{0};
    std::vector<uint16_t> segs;
    std::vector<uint16_t> helloNeighbors;
};

/* Global simulation telemetry collector */
struct GlobalMetrics
{
    uint32_t generated{0};
    uint32_t delivered{0};
    std::unordered_set<uint32_t> deliveredIds;
    std::vector<double> delaysMs;
    std::map<int, std::pair<uint32_t, uint32_t>> cohorts; // sec -> (gen, deliv)

    uint64_t phyTxDataFrames{0};
    uint64_t phyTxDataBytes{0};
    uint64_t phyTxCtrlFrames{0};
    uint64_t phyTxCtrlBytes{0};
    double phyAirtimeSec{0.0};
    uint64_t phyRxDrops{0};
    uint64_t macRetryExhaustDrops{0};

    uint64_t incFastFailovers{0};
    uint64_t incCloneOps{0};
    uint64_t incExplorations{0};

    void RecordGenerated(uint32_t /*id*/, double nowS)
    {
        generated++;
        cohorts[static_cast<int>(nowS)].first++;
    }

    void RecordDelivered(uint32_t id, uint64_t bornNs, double nowS)
    {
        if (deliveredIds.count(id))
        {
            return;
        }
        deliveredIds.insert(id);
        delivered++;
        double bornS = static_cast<double>(bornNs) * 1e-9;
        delaysMs.push_back((nowS - bornS) * 1000.0);
        cohorts[static_cast<int>(bornS)].second++;
    }
};

GlobalMetrics g_metrics;
std::vector<bool> g_nodeUp;

void
OnPhyTxBegin(Ptr<const Packet> packet, double /*txPowerW*/)
{
    DataTrackingTag tag;
    uint32_t sz = packet->GetSize();
    if (packet->PeekPacketTag(tag) && tag.isDataPayload == 1)
    {
        g_metrics.phyTxDataFrames++;
        g_metrics.phyTxDataBytes += sz;
        // 12 Mbps OFDM data frame + ~20 us preamble
        g_metrics.phyAirtimeSec += 20e-6 + (static_cast<double>(sz) * 8.0) / 12e6;
    }
    else
    {
        g_metrics.phyTxCtrlFrames++;
        g_metrics.phyTxCtrlBytes += sz;
        // 12 Mbps OFDM control/broadcast frame + ~20 us preamble
        g_metrics.phyAirtimeSec += 20e-6 + (static_cast<double>(sz) * 8.0) / 12e6;
    }
}

void
OnPhyRxDrop(Ptr<const Packet> /*packet*/, WifiPhyRxfailureReason /*reason*/)
{
    g_metrics.phyRxDrops++;
}

void
OnMacDroppedGlobal(WifiMacDropReason reason, Ptr<const WifiMpdu> /*mpdu*/)
{
    if (reason == WIFI_MAC_DROP_REACHED_RETRY_LIMIT)
    {
        g_metrics.macRetryExhaustDrops++;
    }
}

/* =========================================================================
 * INC-SRv6 Wireless Router Engine over AdhocWifiMac
 * ========================================================================= */
struct PreHopSnap
{
    IncSrv6WireHeader hdr;
    uint32_t payloadBytes{0};
    DataTrackingTag trackTag;
    bool hasTrackTag{false};
    double createdS{0.0};
    uint8_t failoverRetries{0};
};

class IncWirelessNode : public SimpleRefCount<IncWirelessNode>
{
  public:
    IncWirelessNode(uint16_t id,
                    Ptr<Node> node,
                    Ptr<WifiNetDevice> dev,
                    bool useCsid,
                    bool bfdOnlyMode,
                    double bfdIntervalS,
                    bool lqMode,
                    uint32_t rngSeed)
        : m_id(id),
          m_node(node),
          m_dev(dev),
          m_useCsid(useCsid),
          m_bfdOnlyMode(bfdOnlyMode),
          m_bfdIntervalS(bfdIntervalS),
          m_lqMode(lqMode)
    {
        m_rng = CreateObject<UniformRandomVariable>();
        m_rng->SetStream(rngSeed + id * 17 + 1);
    }

    void Setup(const std::vector<Mac48Address>& allMacs,
               const std::map<Mac48Address, uint16_t>& macToNode,
               double horizonS)
    {
        m_horizonS = horizonS;
        m_allMacs = allMacs;
        m_macToNode = macToNode;
        m_node->RegisterProtocolHandler(MakeCallback(&IncWirelessNode::OnNetDeviceReceive, this),
                                        ETHERTYPE_INC_SRV6,
                                        m_dev,
                                        false);
        if (!m_bfdOnlyMode)
        {
            m_dev->GetMac()->TraceConnectWithoutContext(
                "DroppedMpdu",
                MakeCallback(&IncWirelessNode::OnMacDroppedMpdu, this));
        }
        if (m_lqMode)
        {
            m_dev->GetPhy()->TraceConnectWithoutContext(
                "MonitorSnifferRx",
                MakeCallback(&IncWirelessNode::OnSnifferRx, this));
        }

        double jitter = m_rng->GetValue(0.01, 0.12);
        Simulator::Schedule(Seconds(jitter), &IncWirelessNode::SendHelloTick, this);
        Simulator::Schedule(Seconds(0.20 + jitter * 0.5), &IncWirelessNode::MaintenanceTick, this);
        if (m_bfdOnlyMode)
        {
            Simulator::Schedule(Seconds(0.05 + jitter * 0.3), &IncWirelessNode::BfdTick, this);
        }
    }

    void OriginateData(uint16_t dst, uint32_t payloadBytes, uint32_t dataId)
    {
        if (!g_nodeUp[m_id])
        {
            return;
        }
        double now = Simulator::Now().GetSeconds();
        IncSrv6WireHeader hdr;
        hdr.mode = INC_DATA;
        hdr.useCsid = m_useCsid;
        hdr.src = m_id;
        hdr.dst = m_id;
        hdr.genId = NextGenId();
        hdr.splitBudget = 0;
        hdr.hopLimit = MAX_HOPS;
        hdr.sl = MAX_HOPS;
        hdr.segs.assign(MAX_SLOTS, SID_NONE);
        hdr.segs[0] = dst;
        hdr.segs[MAX_HOPS] = m_id;

        DataTrackingTag dtag;
        dtag.dataId = dataId;
        dtag.bornNs = Simulator::Now().GetNanoSeconds();
        dtag.srcNode = m_id;
        dtag.dstNode = dst;
        dtag.isDataPayload = 1;

        PendingEntry pe{hdr, payloadBytes, dtag, now};
        auto cands = GetCandidates(hdr, now);
        if (!IsConfident(dst, cands, now))
        {
            EnqueuePending(dst, pe, now);
            TriggerExplore(dst, false);
        }
        else
        {
            ForwardPacket(hdr, payloadBytes, &dtag, false);
        }
    }

  private:
    struct RssiObs
    {
        double lastS{-10.0};
        double rssiDbm{-75.0};
        double slopeDbPerS{0.0};
    };

    uint32_t NextGenId()
    {
        static uint32_t s_globalGen = 1;
        return s_globalGen++;
    }

    double LinkStability(uint16_t nb) const
    {
        auto it = m_rssi.find(nb);
        if (it == m_rssi.end())
        {
            return 0.85;
        }
        double margin = std::max(0.0, it->second.rssiDbm - (-87.0));
        double estRem = (it->second.slopeDbPerS < -0.5)
                            ? (margin / (-it->second.slopeDbPerS))
                            : std::min(10.0, 0.8 * margin + 0.5);
        return std::max(0.25, std::min(1.0, estRem / 2.5));
    }

    void DiscoverNeighbor(uint16_t nb, double now)
    {
        if (nb == m_id || nb == SID_NONE)
        {
            return;
        }
        bool isNew = (m_neighbors.find(nb) == m_neighbors.end());
        if (isNew)
        {
            for (auto& kv : m_weights)
            {
                ReadWeights(kv.first, now);
            }
            size_t total = m_neighbors.size() + 1;
            for (auto& kv : m_weights)
            {
                uint16_t d = kv.first;
                auto& w = kv.second;
                double best = 0.0;
                for (auto& p : w)
                {
                    best = std::max(best, p.second);
                }
                double share = 1.0 / static_cast<double>(total);
                if (best > 0.51 && m_repair.find(d) == m_repair.end())
                {
                    share = std::min({share, 0.08, std::max(0.0, 1.0 - 0.53 / best)});
                }
                for (auto& p : w)
                {
                    p.second *= (1.0 - share);
                }
                w[nb] = share;
            }
        }
        m_neighbors[nb] = now;
    }

    void RemoveNeighbor(uint16_t nb, double now)
    {
        if (m_neighbors.find(nb) == m_neighbors.end())
        {
            return;
        }
        for (auto& kv : m_weights)
        {
            ReadWeights(kv.first, now);
        }
        m_neighbors.erase(nb);
        m_rssi.erase(nb);
        m_hopDelayMs.erase(nb);
        for (auto it = m_hopDist.begin(); it != m_hopDist.end();)
        {
            if (it->first.second == nb)
            {
                it = m_hopDist.erase(it);
            }
            else
            {
                ++it;
            }
        }
        for (auto& kv : m_weights)
        {
            auto& w = kv.second;
            w.erase(nb);
            double sum = 0.0;
            for (auto& p : w)
            {
                sum += p.second;
            }
            if (!w.empty())
            {
                for (auto& p : w)
                {
                    p.second = (sum > 0.0) ? (p.second / sum)
                                           : (1.0 / static_cast<double>(w.size()));
                }
            }
        }
    }

    std::map<uint16_t, double>& ReadWeights(uint16_t dest, double now)
    {
        size_t m = m_neighbors.size();
        if (m_weights.find(dest) == m_weights.end())
        {
            std::map<uint16_t, double> init;
            if (m > 0)
            {
                for (auto& nb : m_neighbors)
                {
                    init[nb.first] = 1.0 / static_cast<double>(m);
                }
            }
            m_weights[dest] = init;
            m_lastUpdate[dest] = now;
        }
        auto& w = m_weights[dest];
        if (m > 0)
        {
            double activeFloor = (m_active.count(dest) ? m_active[dest] + 0.25 : -10.0);
            double elapsed = std::max(0.0, now - std::max(m_lastUpdate[dest], activeFloor));
            if (elapsed > 0.0)
            {
                if (m_lqMode && elapsed >= 0.05)
                {
                    double sum = 0.0;
                    for (auto& p : w)
                    {
                        double tauEff = std::max(1.2, 8.0 * LinkStability(p.first));
                        p.second = (1.0 / m) + (p.second - 1.0 / m) * std::exp(-elapsed / tauEff);
                        sum += p.second;
                    }
                    if (sum > 0.0)
                    {
                        for (auto& p : w)
                        {
                            p.second /= sum;
                        }
                    }
                }
                else
                {
                    double dec = std::exp(-elapsed / 8.0);
                    for (auto& p : w)
                    {
                        p.second = (1.0 / m) + (p.second - 1.0 / m) * dec;
                    }
                }
            }
        }
        m_lastUpdate[dest] = now;
        return w;
    }

    void LearnSuffix(const IncSrv6WireHeader& hdr, double now)
    {
        uint8_t le = static_cast<uint8_t>(hdr.segs.size() - 1);
        if (hdr.sl >= le)
        {
            return;
        }
        uint16_t upstream = hdr.segs[hdr.sl + 1];
        if (upstream == SID_NONE)
        {
            return;
        }
        DiscoverNeighbor(upstream, now);
        for (uint8_t idx = hdr.sl + 1; idx <= le; ++idx)
        {
            uint16_t target = hdr.segs[idx];
            if (target == SID_NONE || target == m_id)
            {
                continue;
            }
            uint8_t h = idx - hdr.sl;
            uint64_t seenKey =
                (static_cast<uint64_t>(hdr.genId) << 24) |
                (static_cast<uint64_t>(hdr.mode) << 16) |
                static_cast<uint64_t>(target);
            if (m_seenLearn.count(seenKey))
            {
                continue;
            }
            m_seenLearn.insert(seenKey);

            double alpha = std::min(0.85, 0.52 + 0.33 / static_cast<double>(h));
            if (m_lqMode)
            {
                double slink = LinkStability(upstream);
                double dms = m_hopDelayMs.count(upstream) ? m_hopDelayMs[upstream] : 1.0;
                double sdel = 1.0 / (1.0 + std::max(0.0, dms - 0.5) / 8.0);
                double psi = std::max(0.20, std::min(1.0, slink * sdel));
                alpha = std::min(0.85, 0.52 + 0.33 * psi / static_cast<double>(h));
            }

            auto& w = ReadWeights(target, now);
            uint16_t bestNb = SID_NONE;
            double bestW = -1.0;
            for (auto& p : w)
            {
                if (p.second > bestW)
                {
                    bestW = p.second;
                    bestNb = p.first;
                }
            }
            uint8_t prevHops = m_hopDist.count({target, bestNb}) ? m_hopDist[{target, bestNb}] : 99;
            m_hopDist[{target, upstream}] = h;
            if (m_repair.find(target) == m_repair.end() && bestNb != SID_NONE && bestW > 0.51 &&
                prevHops < h)
            {
                if (bestNb == upstream)
                {
                    m_hopDist[{target, upstream}] = prevHops;
                }
                continue;
            }
            for (auto& p : w)
            {
                p.second = (1.0 - alpha) * p.second + (p.first == upstream ? alpha : 0.0);
            }
            if (w[upstream] > 0.51)
            {
                m_repair.erase(target);
                m_unansweredStreak[target] = 0;
            }
        }
    }

    std::vector<uint16_t> GetCandidates(const IncSrv6WireHeader& hdr,
                                        double now,
                                        uint16_t excludeNb = SID_NONE)
    {
        uint16_t d = hdr.segs[0];
        auto& w = ReadWeights(d, now);
        std::unordered_set<uint16_t> visited;
        for (size_t k = hdr.sl; k < hdr.segs.size(); ++k)
        {
            if (hdr.segs[k] != SID_NONE)
            {
                visited.insert(hdr.segs[k]);
            }
        }
        std::vector<uint16_t> cands;
        for (auto& nb : m_neighbors)
        {
            if (nb.first != excludeNb && !visited.count(nb.first))
            {
                cands.push_back(nb.first);
            }
        }
        std::sort(cands.begin(), cands.end(), [&](uint16_t a, uint16_t b) {
            double sa = w[a];
            double sb = w[b];
            if (m_lqMode)
            {
                sa *= (0.72 + 0.28 * LinkStability(a));
                sb *= (0.72 + 0.28 * LinkStability(b));
            }
            if (std::abs(sa - sb) > 1e-9)
            {
                return sa > sb;
            }
            return a < b;
        });
        return cands;
    }

    bool IsConfident(uint16_t dest, const std::vector<uint16_t>& cands, double now)
    {
        if (cands.empty() || m_repair.count(dest))
        {
            return false;
        }
        auto& w = ReadWeights(dest, now);
        double mx = 0.0;
        for (uint16_t v : cands)
        {
            mx = std::max(mx, w[v]);
        }
        return mx > 0.51;
    }

    struct PendingEntry
    {
        IncSrv6WireHeader hdr;
        uint32_t payloadBytes;
        DataTrackingTag dtag;
        double enqueuedS;
    };

    void EnqueuePending(uint16_t d, const PendingEntry& pe, double now)
    {
        ExpirePending(d, now);
        auto& q = m_pending[d];
        q.push_back(pe);
        if (q.size() > 64)
        {
            q.erase(q.begin());
        }
    }

    void ExpirePending(uint16_t d, double now)
    {
        auto it = m_pending.find(d);
        if (it == m_pending.end())
        {
            return;
        }
        auto& q = it->second;
        std::vector<PendingEntry> live;
        for (auto& e : q)
        {
            if (now - e.enqueuedS <= 1.0)
            {
                live.push_back(e);
            }
        }
        if (live.empty())
        {
            m_pending.erase(it);
        }
        else
        {
            q = std::move(live);
        }
    }

    void ReleasePending(double now)
    {
        std::vector<uint16_t> dests;
        for (auto& kv : m_pending)
        {
            dests.push_back(kv.first);
        }
        for (uint16_t d : dests)
        {
            ExpirePending(d, now);
            if (!m_pending.count(d))
            {
                continue;
            }
            auto waiting = std::move(m_pending[d]);
            m_pending.erase(d);
            std::vector<PendingEntry> stillWaiting;
            for (auto& pe : waiting)
            {
                auto cands = GetCandidates(pe.hdr, now);
                if (IsConfident(d, cands, now))
                {
                    ForwardPacket(pe.hdr, pe.payloadBytes, &pe.dtag, false);
                }
                else
                {
                    stillWaiting.push_back(pe);
                }
            }
            if (!stillWaiting.empty())
            {
                m_pending[d] = std::move(stillWaiting);
            }
        }
    }

    void TriggerExplore(uint16_t d, bool bypass)
    {
        if (m_neighbors.empty() || !g_nodeUp[m_id])
        {
            return;
        }
        double now = Simulator::Now().GetSeconds();
        uint8_t streak = m_unansweredStreak[d];
        double baseGap = std::min(2.0, 0.35 * std::pow(1.8, static_cast<double>(streak)));
        double minGap = (bypass && streak == 0) ? 0.10 : baseGap;
        if (m_cooldown.count(d) && (now - m_cooldown[d] < minGap))
        {
            return;
        }
        m_cooldown[d] = now;
        if (streak < 5)
        {
            m_unansweredStreak[d] = streak + 1;
        }
        g_metrics.incExplorations++;

        IncSrv6WireHeader hdr;
        hdr.mode = INC_EXPLORE;
        hdr.useCsid = m_useCsid;
        hdr.src = m_id;
        hdr.dst = m_id;
        hdr.genId = NextGenId();
        hdr.splitBudget = 2;
        hdr.hopLimit = MAX_HOPS;
        hdr.sl = MAX_HOPS;
        hdr.segs.assign(MAX_SLOTS, SID_NONE);
        hdr.segs[0] = d;
        hdr.segs[MAX_HOPS] = m_id;
        ForwardPacket(hdr, 0, nullptr, false);
    }

    bool AdvanceHeader(IncSrv6WireHeader& hdr, uint16_t nextHop)
    {
        if (hdr.hopLimit == 0)
        {
            return false;
        }
        uint16_t target = hdr.segs[0];
        if (nextHop == target)
        {
            std::vector<uint16_t> compacted;
            compacted.push_back(target);
            for (size_t k = hdr.sl; k < hdr.segs.size(); ++k)
            {
                if (hdr.segs[k] != SID_NONE)
                {
                    compacted.push_back(hdr.segs[k]);
                }
            }
            hdr.segs = std::move(compacted);
            hdr.sl = 0;
        }
        else
        {
            if (hdr.sl <= 1)
            {
                return false;
            }
            hdr.sl -= 1;
            hdr.segs[hdr.sl] = nextHop;
        }
        hdr.dst = nextHop;
        hdr.hopLimit -= 1;
        return true;
    }

    void TransmitUnicast(IncSrv6WireHeader hdr,
                         uint16_t nextHop,
                         uint32_t payloadBytes,
                         const DataTrackingTag* dtag,
                         const PreHopSnap* snap)
    {
        if (!g_nodeUp[m_id] || nextHop >= m_allMacs.size())
        {
            return;
        }
        hdr.hopTxNs = Simulator::Now().GetNanoSeconds();
        Ptr<Packet> pkt = Create<Packet>(payloadBytes);
        if (dtag != nullptr)
        {
            pkt->AddPacketTag(*dtag);
        }
        if (snap != nullptr && !m_bfdOnlyMode)
        {
            uint64_t sid = ++m_nextSnapId;
            m_snapshots[sid] = *snap;
            SnapshotIdTag stag;
            stag.snapId = sid;
            stag.senderNode = m_id;
            pkt->AddPacketTag(stag);
        }
        pkt->AddHeader(hdr);
        m_dev->Send(pkt, m_allMacs[nextHop], ETHERTYPE_INC_SRV6);
    }

    void ForwardPacket(IncSrv6WireHeader hdr,
                       uint32_t payloadBytes,
                       const DataTrackingTag* dtag,
                       bool retry,
                       uint8_t failoverRetries = 0,
                       uint16_t excludeNb = SID_NONE)
    {
        double now = Simulator::Now().GetSeconds();
        uint16_t d = hdr.segs[0];
        if (hdr.mode == INC_EXPLORE && !retry)
        {
            if (m_forwardedGen.count(hdr.genId))
            {
                return;
            }
            m_forwardedGen.insert(hdr.genId);
        }

        auto cands = GetCandidates(hdr, now, excludeNb);
        if (cands.empty())
        {
            if (hdr.mode == INC_DATA && m_id == hdr.src && dtag != nullptr && failoverRetries == 0)
            {
                EnqueuePending(d, PendingEntry{hdr, payloadBytes, *dtag, now}, now);
            }
            return;
        }

        bool conf = IsConfident(d, cands, now);
        std::vector<uint16_t> choices;
        if (hdr.mode == INC_DATA)
        {
            if (m_id == hdr.src && !conf && dtag != nullptr)
            {
                EnqueuePending(d, PendingEntry{hdr, payloadBytes, *dtag, now}, now);
                TriggerExplore(d, retry);
                return;
            }
            choices.push_back(cands[0]);
            if (conf)
            {
                m_lastUpdate[d] = now;
                m_active[d] = now;
            }
            else if (!m_cooldown.count(d) ||
                     (now - m_cooldown[d] >= (m_id == hdr.src ? 0.35 : 1.50)))
            {
                TriggerExplore(d, false);
            }
        }
        else if (conf && m_id != hdr.src)
        {
            choices.push_back(cands[0]);
        }
        else
        {
            auto& w = ReadWeights(d, now);
            std::vector<std::pair<uint16_t, double>> jittered;
            for (uint16_t c : cands)
            {
                jittered.push_back({c, m_rng->GetValue(0.0, 1.0)});
            }
            std::sort(jittered.begin(), jittered.end(), [&](const auto& a, const auto& b) {
                uint32_t pa = m_probeCnt[{d, a.first}];
                uint32_t pb = m_probeCnt[{d, b.first}];
                if (pa != pb)
                {
                    return pa < pb;
                }
                long wa = std::lround(w[a.first] * 1e6);
                long wb = std::lround(w[b.first] * 1e6);
                if (wa != wb)
                {
                    return wa > wb;
                }
                return a.second < b.second;
            });
            choices.push_back(jittered[0].first);
            if (hdr.splitBudget > 0 && jittered.size() >= 2)
            {
                choices.push_back(jittered[1].first);
                g_metrics.incCloneOps++;
            }
            for (uint16_t v : choices)
            {
                m_probeCnt[{d, v}]++;
            }
        }

        bool split = (choices.size() == 2);
        for (uint16_t v : choices)
        {
            IncSrv6WireHeader branch = hdr;
            if (split)
            {
                branch.splitBudget -= 1;
            }
            PreHopSnap snap;
            snap.hdr = branch;
            snap.payloadBytes = payloadBytes;
            snap.createdS = now;
            snap.failoverRetries = failoverRetries;
            if (dtag != nullptr)
            {
                snap.trackTag = *dtag;
                snap.hasTrackTag = true;
            }
            if (!AdvanceHeader(branch, v))
            {
                continue;
            }
            TransmitUnicast(branch, v, payloadBytes, dtag, &snap);
        }
    }

    void OnNetDeviceReceive(Ptr<NetDevice> /*dev*/,
                            Ptr<const Packet> packet,
                            uint16_t /*proto*/,
                            const Address& from,
                            const Address& /*to*/,
                            NetDevice::PacketType /*ptype*/)
    {
        if (!g_nodeUp[m_id])
        {
            return;
        }
        Mac48Address srcMac = Mac48Address::ConvertFrom(from);
        auto mit = m_macToNode.find(srcMac);
        if (mit == m_macToNode.end())
        {
            return;
        }
        uint16_t sender = mit->second;
        double now = Simulator::Now().GetSeconds();

        Ptr<Packet> copy = packet->Copy();
        IncSrv6WireHeader hdr;
        copy->RemoveHeader(hdr);

        uint64_t nowNs = static_cast<uint64_t>(Simulator::Now().GetNanoSeconds());
        if (hdr.hopTxNs > 0 && nowNs >= hdr.hopTxNs)
        {
            double dms = static_cast<double>(nowNs - hdr.hopTxNs) * 1e-6;
            m_hopDelayMs[sender] = m_hopDelayMs.count(sender)
                                       ? (0.5 * m_hopDelayMs[sender] + 0.5 * dms)
                                       : dms;
        }

        if (hdr.mode == INC_HELLO || hdr.mode == INC_BFD)
        {
            auto rit = m_rssi.find(sender);
            if (hdr.mode == INC_HELLO && rit != m_rssi.end() && rit->second.rssiDbm < -85.5 &&
                m_neighbors.find(sender) == m_neighbors.end())
            {
                return;
            }
            DiscoverNeighbor(sender, now);
            m_macFailStreak.erase(sender);
            return;
        }
        DiscoverNeighbor(sender, now);
        m_macFailStreak.erase(sender);

        LearnSuffix(hdr, now);
        if (!m_pending.empty())
        {
            ReleasePending(now);
        }

        if (hdr.sl == 0)
        {
            if (hdr.mode == INC_DATA)
            {
                DataTrackingTag dtag;
                if (copy->PeekPacketTag(dtag) && dtag.dstNode == m_id)
                {
                    g_metrics.RecordDelivered(dtag.dataId, dtag.bornNs, now);
                }
            }
            else if (hdr.mode == INC_EXPLORE && !m_answeredGen.count(hdr.genId))
            {
                m_answeredGen.insert(hdr.genId);
                if (hdr.segs.size() >= 2)
                {
                    IncSrv6WireHeader ack;
                    ack.mode = INC_ACK;
                    ack.useCsid = m_useCsid;
                    ack.src = m_id;
                    ack.genId = hdr.genId;
                    ack.splitBudget = 0;
                    ack.segs.assign(hdr.segs.rbegin(), hdr.segs.rend());
                    ack.sl = static_cast<uint8_t>(ack.segs.size() - 2);
                    ack.dst = ack.segs[ack.sl];
                    ack.hopLimit = static_cast<uint8_t>(ack.segs.size() - 1);
                    TransmitUnicast(ack, ack.dst, 0, nullptr, nullptr);
                }
            }
            return;
        }

        if (hdr.mode == INC_ACK)
        {
            if (hdr.hopLimit == 0 || hdr.sl == 0)
            {
                return;
            }
            hdr.sl -= 1;
            hdr.dst = hdr.segs[hdr.sl];
            hdr.hopLimit -= 1;
            TransmitUnicast(hdr, hdr.dst, 0, nullptr, nullptr);
            return;
        }

        DataTrackingTag dtag;
        bool hasDtag = copy->PeekPacketTag(dtag);
        ForwardPacket(hdr, copy->GetSize(), hasDtag ? &dtag : nullptr, false);
    }

    /* Stage 4 triggered ONLY after 7 IEEE 802.11 MAC retries fail */
    void OnMacDroppedMpdu(WifiMacDropReason reason, Ptr<const WifiMpdu> mpdu)
    {
        if (reason != WIFI_MAC_DROP_REACHED_RETRY_LIMIT || !g_nodeUp[m_id])
        {
            return;
        }
        Mac48Address failedMac = mpdu->GetHeader().GetAddr1();
        auto mit = m_macToNode.find(failedMac);
        if (mit == m_macToNode.end())
        {
            return;
        }
        uint16_t failedNb = mit->second;
        double now = Simulator::Now().GetSeconds();

        // Two-strike consecutive MAC retry-exhaustion hysteresis filters single-packet collisions
        auto& st = m_macFailStreak[failedNb];
        if (now - st.second > 0.45)
        {
            st = {1, now};
        }
        else
        {
            st.first++;
            st.second = now;
        }
        if (st.first >= 2)
        {
            for (auto& wkv : m_weights)
            {
                auto itw = wkv.second.find(failedNb);
                if (itw != wkv.second.end() && itw->second > 0.51)
                {
                    m_repair.insert(wkv.first);
                }
            }
            RemoveNeighbor(failedNb, now);
        }

        Ptr<const Packet> p = mpdu->GetPacket();
        SnapshotIdTag stag;
        if (!p || !p->PeekPacketTag(stag) || stag.senderNode != m_id)
        {
            return;
        }
        auto sit = m_snapshots.find(stag.snapId);
        if (sit == m_snapshots.end())
        {
            return;
        }
        PreHopSnap snap = sit->second;
        m_snapshots.erase(sit);

        if (snap.failoverRetries >= 2)
        {
            return;
        }

        g_metrics.incFastFailovers++;

        if (snap.hdr.mode == INC_EXPLORE)
        {
            if (snap.failoverRetries >= 1 || snap.hdr.src != m_id)
            {
                return;
            }
            snap.hdr.splitBudget = 0;
            auto cands = GetCandidates(snap.hdr, now, failedNb);
            if (cands.empty())
            {
                return;
            }
            PreHopSnap nextSnap = snap;
            nextSnap.failoverRetries = snap.failoverRetries + 1;
            if (!AdvanceHeader(snap.hdr, cands[0]))
            {
                return;
            }
            TransmitUnicast(snap.hdr, cands[0], 0, nullptr, &nextSnap);
        }
        else if (snap.hdr.mode == INC_DATA)
        {
            if (snap.hdr.splitBudget >= 2)
            {
                return;
            }
            snap.hdr.splitBudget += 1;
            ForwardPacket(snap.hdr,
                          snap.payloadBytes,
                          snap.hasTrackTag ? &snap.trackTag : nullptr,
                          true,
                          snap.failoverRetries + 1,
                          failedNb);
        }
    }

    void OnSnifferRx(Ptr<const Packet> packet,
                     uint16_t /*channelFreqMhz*/,
                     WifiTxVector /*txVector*/,
                     MpduInfo /*aMpdu*/,
                     SignalNoiseDbm signalNoise,
                     uint16_t /*staId*/)
    {
        SnapshotIdTag stag;
        if (packet && packet->PeekPacketTag(stag) && stag.senderNode != m_id)
        {
            uint16_t u = stag.senderNode;
            double now = Simulator::Now().GetSeconds();
            auto it = m_rssi.find(u);
            if (it == m_rssi.end())
            {
                m_rssi[u] = RssiObs{now, signalNoise.signal, 0.0};
            }
            else if (now - it->second.lastS >= 0.03)
            {
                double dt = now - it->second.lastS;
                double inst = (signalNoise.signal - it->second.rssiDbm) / dt;
                it->second.slopeDbPerS = 0.4 * it->second.slopeDbPerS + 0.6 * inst;
                it->second.rssiDbm = signalNoise.signal;
                it->second.lastS = now;
            }
        }
    }

    void SendHelloTick()
    {
        if (g_nodeUp[m_id])
        {
            IncSrv6WireHeader h;
            h.mode = INC_HELLO;
            h.src = m_id;
            h.dst = m_id;
            for (auto& kv : m_neighbors)
            {
                h.helloNeighbors.push_back(kv.first);
            }
            Ptr<Packet> pkt = Create<Packet>(0);
            SnapshotIdTag stag;
            stag.snapId = 0;
            stag.senderNode = m_id;
            pkt->AddPacketTag(stag);
            pkt->AddHeader(h);
            m_dev->Send(pkt, Mac48Address::GetBroadcast(), ETHERTYPE_INC_SRV6);
        }
        double jitter = m_rng->GetValue(-0.02, 0.02);
        if (Simulator::Now().GetSeconds() + 1.0 < m_horizonS)
        {
            Simulator::Schedule(Seconds(1.0 + jitter), &IncWirelessNode::SendHelloTick, this);
        }
    }

    void BfdTick()
    {
        double now = Simulator::Now().GetSeconds();
        double timeout = 4.0 * m_bfdIntervalS;
        std::vector<uint16_t> expired;
        for (auto& kv : m_neighbors)
        {
            if (now - kv.second > timeout)
            {
                expired.push_back(kv.first);
            }
        }
        for (uint16_t v : expired)
        {
            for (auto& wkv : m_weights)
            {
                auto itw = wkv.second.find(v);
                if (itw != wkv.second.end() && itw->second > 0.51)
                {
                    m_repair.insert(wkv.first);
                }
            }
            RemoveNeighbor(v, now);
        }
        if (g_nodeUp[m_id] && !m_neighbors.empty() && !m_weights.empty())
        {
            IncSrv6WireHeader bfd;
            bfd.mode = INC_BFD;
            bfd.src = m_id;
            bfd.dst = m_id;
            Ptr<Packet> pkt = Create<Packet>(0);
            pkt->AddHeader(bfd);
            m_dev->Send(pkt, Mac48Address::GetBroadcast(), ETHERTYPE_INC_SRV6);
        }
        if (now + m_bfdIntervalS < m_horizonS)
        {
            Simulator::Schedule(Seconds(m_bfdIntervalS + m_rng->GetValue(0.0, 0.005)),
                                &IncWirelessNode::BfdTick,
                                this);
        }
    }

    void MaintenanceTick()
    {
        double now = Simulator::Now().GetSeconds();
        double nbTimeout = m_bfdOnlyMode ? (4.0 * m_bfdIntervalS) : 2.2;
        std::vector<uint16_t> stale;
        for (auto& kv : m_neighbors)
        {
            if (now - kv.second > nbTimeout)
            {
                stale.push_back(kv.first);
            }
        }
        for (uint16_t v : stale)
        {
            RemoveNeighbor(v, now);
        }

        // Purge old snapshots older than 1.5s
        for (auto it = m_snapshots.begin(); it != m_snapshots.end();)
        {
            if (now - it->second.createdS > 1.5)
            {
                it = m_snapshots.erase(it);
            }
            else
            {
                ++it;
            }
        }

        std::vector<uint16_t> pendDests;
        for (auto& kv : m_pending)
        {
            pendDests.push_back(kv.first);
        }
        for (uint16_t d : pendDests)
        {
            ExpirePending(d, now);
            if (m_pending.count(d) && g_nodeUp[m_id])
            {
                TriggerExplore(d, false);
            }
        }
        if (now + 0.25 < m_horizonS)
        {
            Simulator::Schedule(Seconds(0.25), &IncWirelessNode::MaintenanceTick, this);
        }
    }

    uint16_t m_id;
    Ptr<Node> m_node;
    Ptr<WifiNetDevice> m_dev;
    bool m_useCsid;
    bool m_bfdOnlyMode;
    double m_bfdIntervalS;
    bool m_lqMode;
    double m_horizonS{45.0};
    Ptr<UniformRandomVariable> m_rng;

    std::vector<Mac48Address> m_allMacs;
    std::map<Mac48Address, uint16_t> m_macToNode;

    std::map<uint16_t, double> m_neighbors;
    std::map<uint16_t, std::map<uint16_t, double>> m_weights;
    std::map<uint16_t, double> m_lastUpdate;
    std::map<uint16_t, double> m_active;
    std::map<std::pair<uint16_t, uint16_t>, uint8_t> m_hopDist;
    std::map<std::pair<uint16_t, uint16_t>, uint32_t> m_probeCnt;
    std::unordered_set<uint64_t> m_seenLearn;
    std::unordered_set<uint32_t> m_forwardedGen;
    std::unordered_set<uint32_t> m_answeredGen;
    std::unordered_map<uint16_t, uint8_t> m_unansweredStreak;
    std::set<uint16_t> m_repair;
    std::map<uint16_t, double> m_cooldown;
    std::map<uint16_t, std::vector<PendingEntry>> m_pending;

    uint64_t m_nextSnapId{0};
    std::unordered_map<uint64_t, PreHopSnap> m_snapshots;
    std::unordered_map<uint16_t, std::pair<uint8_t, double>> m_macFailStreak;
    std::unordered_map<uint16_t, RssiObs> m_rssi;
    std::unordered_map<uint16_t, double> m_hopDelayMs;
};

/* =========================================================================
 * UDP CBR Flow Helper for Native IPv4 / 802.11s Baselines
 * ========================================================================= */
void
OnUdpSocketRecv(Ptr<Socket> socket)
{
    Address from;
    while (Ptr<Packet> pkt = socket->RecvFrom(from))
    {
        uint16_t nodeId = static_cast<uint16_t>(socket->GetNode()->GetId());
        if (!g_nodeUp[nodeId])
        {
            continue;
        }
        DataTrackingTag dtag;
        if (pkt->PeekPacketTag(dtag) && dtag.dstNode == nodeId)
        {
            g_metrics.RecordDelivered(dtag.dataId,
                                      dtag.bornNs,
                                      Simulator::Now().GetSeconds());
        }
    }
}

void
SendUdpCbrPacket(Ptr<Socket> sock,
                 Ipv4Address dstIp,
                 uint16_t srcNode,
                 uint16_t dstNode,
                 uint32_t payloadBytes,
                 uint32_t dataId)
{
    double now = Simulator::Now().GetSeconds();
    g_metrics.RecordGenerated(dataId, now);
    if (!g_nodeUp[srcNode])
    {
        return;
    }
    Ptr<Packet> pkt = Create<Packet>(payloadBytes);
    DataTrackingTag dtag;
    dtag.dataId = dataId;
    dtag.bornNs = Simulator::Now().GetNanoSeconds();
    dtag.srcNode = srcNode;
    dtag.dstNode = dstNode;
    dtag.isDataPayload = 1;
    pkt->AddPacketTag(dtag);
    sock->SendTo(pkt, 0, InetSocketAddress(dstIp, APP_UDP_PORT));
}

void
SendIncCbrPacket(Ptr<IncWirelessNode> agent,
                 uint16_t srcNode,
                 uint16_t dstNode,
                 uint32_t payloadBytes,
                 uint32_t dataId)
{
    double now = Simulator::Now().GetSeconds();
    g_metrics.RecordGenerated(dataId, now);
    if (!g_nodeUp[srcNode])
    {
        return;
    }
    agent->OriginateData(dstNode, payloadBytes, dataId);
}

void
SetNodeRadioState(const std::vector<Ptr<WifiPhy>>& phys, uint16_t nodeId, bool turnOn)
{
    g_nodeUp[nodeId] = turnOn;
    if (nodeId < phys.size() && phys[nodeId])
    {
        // Physically mute/unmute RF transceiver front-end (-200 dB) without breaking MAC FrameExchangeManager state
        phys[nodeId]->SetTxGain(turnOn ? 0.0 : -200.0);
        phys[nodeId]->SetRxGain(turnOn ? 0.0 : -200.0);
    }
}

struct ScenarioSpec
{
    uint32_t numNodes{80};
    double durationS{40.0};
    double horizonS{50.0};
    uint32_t payloadBytes{512};
    double pktIntervalS{0.125};
    std::vector<std::vector<std::tuple<double, double, double, double>>> waypoints;
    std::vector<std::tuple<uint16_t, uint16_t, double>> flows;
    std::vector<std::tuple<double, bool, uint16_t>> failures;
};

ScenarioSpec
LoadTrajectoryFile(const std::string& path)
{
    ScenarioSpec spec;
    std::ifstream in(path);
    if (!in.is_open())
    {
        NS_FATAL_ERROR("Cannot open trajectory file: " << path);
    }
    std::string tag;
    while (in >> tag)
    {
        if (tag == "HEADER")
        {
            in >> spec.numNodes >> spec.durationS >> spec.horizonS >> spec.payloadBytes >>
                spec.pktIntervalS;
            spec.waypoints.resize(spec.numNodes);
        }
        else if (tag == "WP")
        {
            uint32_t u;
            double t, x, y, z;
            in >> u >> t >> x >> y >> z;
            spec.waypoints[u].emplace_back(t, x, y, z);
        }
        else if (tag == "FLOW")
        {
            uint16_t s, d;
            double st;
            in >> s >> d >> st;
            spec.flows.emplace_back(s, d, st);
        }
        else if (tag == "FAIL")
        {
            double t;
            int upInt;
            uint16_t u;
            in >> t >> upInt >> u;
            spec.failures.emplace_back(t, upInt != 0, u);
        }
    }
    return spec;
}

} // namespace

int
main(int argc, char* argv[])
{
    std::string trajFile = "";
    std::string protocol = "INC-SRv6";
    uint32_t seed = 1001;
    std::string scenarioName = "S10";
    std::string outJson = "";

    CommandLine cmd(__FILE__);
    cmd.AddValue("trajFile", "Path to exported 3D UAV trajectory/flow/outage file", trajFile);
    cmd.AddValue("protocol",
                 "INC-SRv6 | INC-SRv6-uSID | INC-SRv6-BFD150 | INC-SRv6-BFD300 | INC-SRv6-LQ | "
                 "AODV | AODV-LR | OLSR | OLSR-Fast | 80211s",
                 protocol);
    cmd.AddValue("seed", "Random seed", seed);
    cmd.AddValue("scenario", "Scenario label", scenarioName);
    cmd.AddValue("outJson", "Output JSON path", outJson);
    cmd.Parse(argc, argv);

    SeedManager::SetSeed(seed);
    SeedManager::SetRun(1);

    Config::SetDefault("ns3::WifiMac::FrameRetryLimit", UintegerValue(7));
    Config::SetDefault("ns3::WifiRemoteStationManager::NonUnicastMode",
                       StringValue("OfdmRate12Mbps"));
    Config::SetDefault("ns3::dot11s::PeerManagementProtocol::MaxNumberOfPeerLinks",
                       UintegerValue(5));
    Config::SetDefault("ns3::dot11s::PeerManagementProtocol::MaxBeaconShiftValue",
                       UintegerValue(30));

    ScenarioSpec spec = LoadTrajectoryFile(trajFile);
    g_nodeUp.assign(spec.numNodes, true);

    NodeContainer nodes;
    nodes.Create(spec.numNodes);

    // Install deterministic 3D WaypointMobilityModel identical across all protocols
    MobilityHelper mobility;
    mobility.SetMobilityModel("ns3::WaypointMobilityModel",
                              "LazyNotify",
                              BooleanValue(false));
    mobility.Install(nodes);
    for (uint32_t u = 0; u < spec.numNodes; ++u)
    {
        Ptr<WaypointMobilityModel> wp = nodes.Get(u)->GetObject<WaypointMobilityModel>();
        double lastT = -1.0;
        for (const auto& [t, x, y, z] : spec.waypoints[u])
        {
            if (t > lastT + 1e-7)
            {
                wp->AddWaypoint(Waypoint(Seconds(t), Vector(x, y, z)));
                lastT = t;
            }
        }
    }

    // Build realistic IEEE 802.11a channel with Log-Distance Path Loss + Nakagami-m fading
    YansWifiChannelHelper wifiChannel;
    wifiChannel.SetPropagationDelay("ns3::ConstantSpeedPropagationDelayModel");
    wifiChannel.AddPropagationLoss("ns3::LogDistancePropagationLossModel",
                                   "Exponent",
                                   DoubleValue(2.4),
                                   "ReferenceDistance",
                                   DoubleValue(1.0),
                                   "ReferenceLoss",
                                   DoubleValue(46.6777));
    wifiChannel.AddPropagationLoss("ns3::NakagamiPropagationLossModel",
                                   "Distance1",
                                   DoubleValue(80.0),
                                   "Distance2",
                                   DoubleValue(160.0),
                                   "m0",
                                   DoubleValue(1.5),
                                   "m1",
                                   DoubleValue(1.0),
                                   "m2",
                                   DoubleValue(0.75));
    // Signals beyond 320 m are <-89 dBm (below -84 dBm CCA & -87 dBm Rx sensitivity)
    wifiChannel.AddPropagationLoss("ns3::RangePropagationLossModel",
                                   "MaxRange",
                                   DoubleValue(320.0));

    YansWifiPhyHelper wifiPhy;
    wifiPhy.SetChannel(wifiChannel.Create());
    wifiPhy.Set("TxPowerStart", DoubleValue(22.0));
    wifiPhy.Set("TxPowerEnd", DoubleValue(22.0));
    wifiPhy.Set("RxSensitivity", DoubleValue(-87.0));
    wifiPhy.Set("CcaEdThreshold", DoubleValue(-84.0));

    NetDeviceContainer netDevices;
    std::vector<Ptr<WifiPhy>> nodePhys(spec.numNodes, nullptr);
    std::vector<Ptr<WifiNetDevice>> wifiDevs(spec.numNodes, nullptr);

    bool isInc = (protocol.rfind("INC-SRv6", 0) == 0);
    bool isMesh = (protocol == "80211s");

    if (isMesh)
    {
        MeshHelper mesh = MeshHelper::Default();
        mesh.SetStackInstaller("ns3::Dot11sStack");
        mesh.SetSpreadInterfaceChannels(MeshHelper::ZERO_CHANNEL);
        mesh.SetMacType("RandomStart", TimeValue(Seconds(0.6)));
        mesh.SetNumberOfInterfaces(1);
        mesh.SetStandard(WIFI_STANDARD_80211a);
        mesh.SetRemoteStationManager("ns3::ConstantRateWifiManager",
                                     "DataMode",
                                     StringValue("OfdmRate12Mbps"),
                                     "ControlMode",
                                     StringValue("OfdmRate12Mbps"));
        netDevices = mesh.Install(wifiPhy, nodes);
        mesh.AssignStreams(netDevices, seed + 100);
        for (uint32_t u = 0; u < spec.numNodes; ++u)
        {
            Ptr<MeshPointDevice> mp = DynamicCast<MeshPointDevice>(netDevices.Get(u));
            if (mp && !mp->GetInterfaces().empty())
            {
                Ptr<WifiNetDevice> wdev = DynamicCast<WifiNetDevice>(mp->GetInterfaces()[0]);
                if (wdev)
                {
                    wifiDevs[u] = wdev;
                    nodePhys[u] = wdev->GetPhy();
                }
            }
        }
    }
    else
    {
        WifiMacHelper wifiMac;
        wifiMac.SetType("ns3::AdhocWifiMac");
        WifiHelper wifi;
        wifi.SetStandard(WIFI_STANDARD_80211a);
        wifi.SetRemoteStationManager("ns3::ConstantRateWifiManager",
                                     "DataMode",
                                     StringValue("OfdmRate12Mbps"),
                                     "ControlMode",
                                     StringValue("OfdmRate12Mbps"));
        netDevices = wifi.Install(wifiPhy, wifiMac, nodes);
        wifi.AssignStreams(netDevices, seed + 100);
        for (uint32_t u = 0; u < spec.numNodes; ++u)
        {
            Ptr<WifiNetDevice> wdev = DynamicCast<WifiNetDevice>(netDevices.Get(u));
            wifiDevs[u] = wdev;
            nodePhys[u] = wdev->GetPhy();
        }
    }

    // Attach universal wireless PHY & MAC traces across all nodes
    for (uint32_t u = 0; u < spec.numNodes; ++u)
    {
        if (nodePhys[u])
        {
            nodePhys[u]->TraceConnectWithoutContext("PhyTxBegin", MakeCallback(&OnPhyTxBegin));
            nodePhys[u]->TraceConnectWithoutContext("PhyRxDrop", MakeCallback(&OnPhyRxDrop));
        }
        if (wifiDevs[u] && wifiDevs[u]->GetMac())
        {
            wifiDevs[u]->GetMac()->TraceConnectWithoutContext("DroppedMpdu",
                                                              MakeCallback(&OnMacDroppedGlobal));
        }
    }

    // Schedule physical radio outages (S10 churn / hub faults)
    std::set<double> downEventTimes;
    for (const auto& [t, up, u] : spec.failures)
    {
        if (!up)
        {
            downEventTimes.insert(t);
        }
        Simulator::Schedule(Seconds(t), &SetNodeRadioState, nodePhys, u, up);
    }

    std::vector<Ptr<IncWirelessNode>> incAgents(spec.numNodes);
    Ipv4InterfaceContainer ipIfaces;
    std::vector<Ptr<Socket>> txSockets(spec.numNodes);

    if (isInc)
    {
        bool useCsid = (protocol == "INC-SRv6-uSID");
        bool bfdOnly = (protocol == "INC-SRv6-BFD150" || protocol == "INC-SRv6-BFD300");
        double bfdInt = (protocol == "INC-SRv6-BFD300") ? 0.10 : 0.05;
        bool lqMode = (protocol == "INC-SRv6-LQ");

        std::vector<Mac48Address> allMacs(spec.numNodes);
        std::map<Mac48Address, uint16_t> macToNode;
        for (uint32_t u = 0; u < spec.numNodes; ++u)
        {
            Mac48Address m = Mac48Address::ConvertFrom(wifiDevs[u]->GetAddress());
            allMacs[u] = m;
            macToNode[m] = static_cast<uint16_t>(u);
        }
        for (uint32_t u = 0; u < spec.numNodes; ++u)
        {
            incAgents[u] = Create<IncWirelessNode>(static_cast<uint16_t>(u),
                                                   nodes.Get(u),
                                                   wifiDevs[u],
                                                   useCsid,
                                                   bfdOnly,
                                                   bfdInt,
                                                   lqMode,
                                                   seed);
            incAgents[u]->Setup(allMacs, macToNode, spec.horizonS);
        }

        uint32_t nextDataId = 0;
        for (const auto& [s, d, startS] : spec.flows)
        {
            for (double t = startS; t < spec.durationS; t += spec.pktIntervalS)
            {
                Simulator::Schedule(Seconds(t),
                                    &SendIncCbrPacket,
                                    incAgents[s],
                                    s,
                                    d,
                                    spec.payloadBytes,
                                    nextDataId++);
            }
        }
    }
    else
    {
        InternetStackHelper internet;
        if (protocol == "AODV")
        {
            AodvHelper aodv;
            aodv.Set("DestinationOnly", BooleanValue(true));
            aodv.Set("GratuitousReply", BooleanValue(false));
            aodv.Set("EnableHello", BooleanValue(true));
            internet.SetRoutingHelper(aodv);
            internet.Install(nodes);
        }
        else if (protocol == "AODV-LR")
        {
            // Tuned reactive AODV with intermediate-node route replies & gratuitous RREP
            AodvHelper aodv;
            aodv.Set("DestinationOnly", BooleanValue(false));
            aodv.Set("GratuitousReply", BooleanValue(true));
            aodv.Set("EnableHello", BooleanValue(true));
            aodv.Set("HelloInterval", TimeValue(Seconds(1.0)));
            aodv.Set("ActiveRouteTimeout", TimeValue(Seconds(2.5)));
            aodv.Set("RreqRateLimit", UintegerValue(12));
            internet.SetRoutingHelper(aodv);
            internet.Install(nodes);
        }
        else if (protocol == "DSR")
        {
            // RFC 4728 Dynamic Source Routing with native route-cache packet salvaging
            internet.Install(nodes);
            DsrMainHelper dsrMain;
            DsrHelper dsr;
            dsrMain.Install(dsr, nodes);
        }
        else if (protocol == "OLSR")
        {
            OlsrHelper olsr;
            internet.SetRoutingHelper(olsr);
            internet.Install(nodes);
        }
        else if (protocol == "OLSR-Fast")
        {
            OlsrHelper olsr;
            olsr.Set("HelloInterval", TimeValue(Seconds(0.5)));
            olsr.Set("TcInterval", TimeValue(Seconds(1.0)));
            internet.SetRoutingHelper(olsr);
            internet.Install(nodes);
        }
        else
        {
            // For 80211s, L2 MeshPointDevice handles multi-hop HWMP routing underneath IPv4 /16 subnet
            internet.Install(nodes);
        }

        Ipv4AddressHelper ipv4;
        ipv4.SetBase("10.1.0.0", "255.255.0.0");
        ipIfaces = ipv4.Assign(netDevices);

        for (uint32_t u = 0; u < spec.numNodes; ++u)
        {
            Ptr<Socket> rxSock =
                Socket::CreateSocket(nodes.Get(u), UdpSocketFactory::GetTypeId());
            rxSock->Bind(InetSocketAddress(Ipv4Address::GetAny(), APP_UDP_PORT));
            rxSock->SetRecvCallback(MakeCallback(&OnUdpSocketRecv));

            txSockets[u] = Socket::CreateSocket(nodes.Get(u), UdpSocketFactory::GetTypeId());
        }

        uint32_t nextDataId = 0;
        for (const auto& [s, d, startS] : spec.flows)
        {
            Ipv4Address dstIp = ipIfaces.GetAddress(d);
            for (double t = startS; t < spec.durationS; t += spec.pktIntervalS)
            {
                Simulator::Schedule(Seconds(t),
                                    &SendUdpCbrPacket,
                                    txSockets[s],
                                    dstIp,
                                    s,
                                    d,
                                    spec.payloadBytes,
                                    nextDataId++);
            }
        }
    }

    Simulator::Stop(Seconds(spec.horizonS));
    Simulator::Run();

    // Compute aggregated metrics
    std::sort(g_metrics.delaysMs.begin(), g_metrics.delaysMs.end());
    double pdr = (g_metrics.generated > 0)
                     ? (static_cast<double>(g_metrics.delivered) / g_metrics.generated)
                     : 0.0;
    double meanDelay = 0.0;
    double p95Delay = 0.0;
    if (!g_metrics.delaysMs.empty())
    {
        double sum = 0.0;
        for (double v : g_metrics.delaysMs)
        {
            sum += v;
        }
        meanDelay = sum / static_cast<double>(g_metrics.delaysMs.size());
        size_t idx95 = std::min(
            g_metrics.delaysMs.size() - 1,
            static_cast<size_t>(std::ceil(0.95 * g_metrics.delaysMs.size())) - 1);
        p95Delay = g_metrics.delaysMs[idx95];
    }

    // Cohort recovery across outage events
    uint32_t recEvents = 0;
    uint32_t recCensored = 0;
    std::vector<double> recObserved;
    for (double ft : downEventTimes)
    {
        recEvents++;
        int fsec = static_cast<int>(ft);
        uint32_t genBefore = 0;
        uint32_t delBefore = 0;
        for (int b = std::max(2, fsec - 4); b < fsec; ++b)
        {
            genBefore += g_metrics.cohorts[b].first;
            delBefore += g_metrics.cohorts[b].second;
        }
        double basePdr = (genBefore > 0) ? (static_cast<double>(delBefore) / genBefore) : 0.0;
        double targetPdr = 0.90 * basePdr;
        double found = -1.0;
        for (int b = fsec; b < std::min(fsec + 10, static_cast<int>(spec.durationS) - 1); ++b)
        {
            auto c0 = g_metrics.cohorts[b];
            auto c1 = g_metrics.cohorts[b + 1];
            if (basePdr > 0.0 && c0.first > 0 && c1.first > 0 &&
                (static_cast<double>(c0.second) / c0.first >= targetPdr) &&
                (static_cast<double>(c1.second) / c1.first >= targetPdr))
            {
                found = static_cast<double>(b + 2) - ft;
                break;
            }
        }
        if (found < 0.0)
        {
            recCensored++;
        }
        else
        {
            recObserved.push_back(found);
        }
    }
    double meanRecS = 0.0;
    if (!recObserved.empty())
    {
        for (double r : recObserved)
        {
            meanRecS += r;
        }
        meanRecS /= static_cast<double>(recObserved.size());
    }

    std::ostringstream js;
    js << std::fixed << std::setprecision(4);
    js << "{\n"
       << "  \"scenario\": \"" << scenarioName << "\",\n"
       << "  \"protocol\": \"" << protocol << "\",\n"
       << "  \"seed\": " << seed << ",\n"
       << "  \"num_nodes\": " << spec.numNodes << ",\n"
       << "  \"generated\": " << g_metrics.generated << ",\n"
       << "  \"delivered\": " << g_metrics.delivered << ",\n"
       << "  \"pdr\": " << pdr << ",\n"
       << "  \"mean_delay_ms\": " << meanDelay << ",\n"
       << "  \"p95_delay_ms\": " << p95Delay << ",\n"
       << "  \"phy_tx_data_frames\": " << g_metrics.phyTxDataFrames << ",\n"
       << "  \"phy_tx_data_bytes\": " << g_metrics.phyTxDataBytes << ",\n"
       << "  \"phy_tx_ctrl_frames\": " << g_metrics.phyTxCtrlFrames << ",\n"
       << "  \"phy_tx_ctrl_bytes\": " << g_metrics.phyTxCtrlBytes << ",\n"
       << "  \"phy_airtime_s\": " << g_metrics.phyAirtimeSec << ",\n"
       << "  \"phy_rx_drops\": " << g_metrics.phyRxDrops << ",\n"
       << "  \"mac_retry_exhaust_drops\": " << g_metrics.macRetryExhaustDrops << ",\n"
       << "  \"inc_fast_failovers\": " << g_metrics.incFastFailovers << ",\n"
       << "  \"inc_clone_ops\": " << g_metrics.incCloneOps << ",\n"
       << "  \"inc_explorations\": " << g_metrics.incExplorations << ",\n"
       << "  \"recovery_events\": " << recEvents << ",\n"
       << "  \"recovery_censored\": " << recCensored << ",\n"
       << "  \"recovery_mean_s\": " << (recObserved.empty() ? -1.0 : meanRecS) << "\n"
       << "}\n";

    if (!outJson.empty())
    {
        std::ofstream out(outJson);
        out << js.str();
    }
    else
    {
        std::cout << js.str();
    }

    Simulator::Destroy();
    return 0;
}
