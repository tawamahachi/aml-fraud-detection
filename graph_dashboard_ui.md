# Graph Network — Dashboard UI Integration

How the Neo4j graph features will be presented across 4 touchpoints in the existing AML Sentinel dashboard.

---

## Overview: 4 Integration Points

```mermaid
graph LR
    A["① Stats Bar<br/>New graph alerts count"] --> B["② Detail Panel<br/>Graph Intelligence section"]
    B --> C["③ New Graph Network Tab<br/>Interactive D3.js visualization"]
    C --> D["④ Enhanced Fraud Patterns<br/>Graph-detected AML typologies"]
```

| Touchpoint | What Changes | User Value |
|---|---|---|
| **Stats Bar** | New "Graph Alerts" stat card | At-a-glance count of active pattern alerts (cycles, smurfing, chains) |
| **Detail Panel** | New "Graph Network Intelligence" section | Per-transaction graph risk score + features when analyst clicks a transaction |
| **Graph Network Tab** | Entirely new tab with D3.js force graph | Interactive network exploration — click any account to see its subgraph |
| **Fraud Patterns** | Graph patterns mixed into existing section | Round-tripping, smurfing, layering chain alerts alongside existing ML patterns |

---

## ① Detail Panel — "Graph Network Intelligence" Section

When an analyst clicks a transaction in the live feed, the right-side detail panel currently shows:
- Transaction Info → Analysis Summary → Fraud Patterns → AI Fraud Detection → Sanctions Screening

**We add a new section between "AI Fraud Detection" and "Sanctions Screening":**

![Detail panel with new Graph Network Intelligence section](C:\Users\tawan\.gemini\antigravity\brain\b8136be9-f308-4593-83a8-e4cf612d64b0\detail_panel_mockup_1776793466489.png)

### What it shows:

**Graph Risk Score** — A circular gauge (0.0–1.0) with color coding:
- 🟢 0.0–0.3: Low graph risk
- 🟡 0.3–0.6: Moderate graph risk  
- 🟠 0.6–0.8: High graph risk
- 🔴 0.8–1.0: Critical graph risk

**Feature Grid** (2×3 layout):
| Metric | Description | Visual |
|---|---|---|
| Degree In | Incoming transaction count | Numeric |
| Degree Out | Outgoing transaction count | Numeric |
| Counterparties | Distinct accounts transacted with | Numeric |
| Shared Devices | Accounts sharing same device | Numeric (highlighted if > 0) |
| Shared IPs | Accounts sharing same IP | Numeric (highlighted if > 0) |
| 24h Volume | Total transaction volume in 24h | Currency formatted |

**Boolean Flags** (inline, color-coded):
- `has_cycle` → 🔴 RED if true, 🟢 GREEN if false
- `rapid_fan_in` → 🔴 RED if true, 🟢 GREEN if false

**Triggered AML Patterns** (stacked cards with severity border):
- Same card design as existing "Detected Fraud Patterns" section
- Patterns: Round-tripping (CRITICAL), Smurfing (HIGH), Layering Chain (HIGH)
- Each card shows severity badge + pattern name + details

**"View Full Graph →"** link button — Opens the Graph Network tab focused on that account.

### Data Source
```
GET /api/v1/graph/risk/{account_id}
→ { graph_features: {...}, patterns: [...] }
```

---

## ② New "Graph Network" Tab

A brand new tab alongside Monitor, Analytics, Alerts, Watchlists, Reports.

![Graph Network tab with interactive force-directed visualization](C:\Users\tawan\.gemini\antigravity\brain\b8136be9-f308-4593-83a8-e4cf612d64b0\graph_network_tab_1776793484392.png)

### Layout: Two-Column (60/40)

**Left Panel — Interactive Force Graph (D3.js)**
- **Account nodes**: Cyan circles, sized by transaction volume
- **Device nodes**: Purple hexagons (smaller)
- **IP nodes**: Green diamonds (smaller)  
- **SENT edges**: Directed arrows with amount labels on hover
- **USES_DEVICE / USES_IP edges**: Dashed lines
- **Cycle highlighting**: Detected round-trip paths glow red with animated pulse
- **Controls**: Zoom, pan, depth slider (1–4 hops), search by account ID

**Right Panel — Account Risk Profile**
- Account ID + KYC tier + country
- Graph Risk Score gauge
- All 10 graph features in a compact list
- Active AML patterns section (same cards as detail panel)
- "Screen this account" button → runs full graph risk assessment

### Interaction Flow
1. Analyst searches for account or clicks from detail panel
2. D3.js renders the 2-hop subgraph from `/api/v1/graph/subgraph/{account_id}`
3. Clicking a node in the graph loads that node's risk profile in the right panel
4. Red-highlighted paths show detected cycles/chains

### Data Source
```
GET /api/v1/graph/subgraph/{account_id}?depth=2
→ { nodes: [{id, type, label, ...}], links: [{source, target, amount, ...}] }
```

### Technology
- **D3.js v7** force simulation (loaded from CDN alongside existing Chart.js/Three.js)
- Canvas renderer for performance (handles 500+ nodes smoothly)
- Same dark terminal aesthetic as existing charts

---

## ③ Stats Bar — New "Graph Alerts" Card

Add a 7th stat card to the existing stats bar:

```
┌──────────────┐
│ GRAPH ALERTS │  ← new magenta-accented card
│     3        │  ← count of accounts with active patterns
│ 🔴 1 cycle   │  ← breakdown tooltip on hover
└──────────────┘
```

- **Color**: Magenta accent (matching the existing color palette)
- **Value**: Count of accounts with at least one active graph pattern alert
- **Tooltip**: Breakdown by pattern type (e.g., "1 round-trip, 1 smurfing, 1 chain")
- **Click**: Navigates to Graph Network tab showing the patterns list

### Data Source
```
GET /api/v1/graph/patterns?page=1&page_size=1
→ { total: 3, ... }  (we only need the count for the stat card)
```

---

## ④ Enhanced Fraud Patterns Section

The existing "Detected Fraud Patterns" section in the detail panel already renders pattern cards for ML-detected patterns (structuring, velocity, high-risk destination, etc.).

**Graph-detected patterns are seamlessly mixed in** using the exact same card format:

```
┌─ CRITICAL ─────────────────────────────────┐
│ 🔴 Round-Tripping Detected                 │
│ Cycle: ACC-042 → ACC-018 → ACC-091 → ACC-042│
│ Source: Graph Network Analysis              │
└─────────────────────────────────────────────┘
┌─ HIGH ─────────────────────────────────────┐
│ 🟠 Smurfing Pattern (Fan-In)              │
│ 7 distinct senders within 1 hour           │
│ Source: Graph Network Analysis              │
└─────────────────────────────────────────────┘
┌─ HIGH ─────────────────────────────────────┐
│ 🟠 Layering Chain Detected                │
│ Chain depth: 6 hops, ending at ACC-199     │
│ Source: Graph Network Analysis              │
└─────────────────────────────────────────────┘
```

These are returned in the screening response alongside existing ML patterns and sorted by severity (CRITICAL first), so graph patterns will naturally appear at the top when they're active.

---

## Implementation in aml_monitor.html

### Changes Summary

| Area | Change |
|---|---|
| **CSS** | ~80 lines: graph gauge, feature grid, D3 container, node styles |
| **HTML structure** | New `tab-graph` div, new stat card, sidebar button with graph icon |
| **JavaScript** | ~300 lines: D3 force graph, graph data fetching, risk profile rendering |
| **Tab navigation** | Add "Graph Network" to `switchTab()` function |
| **Detail panel** | ~50 lines in `renderDetail()`: graph intelligence section |
| **External deps** | Add D3.js v7 from CDN (`<script>` tag) |

### Rendering Logic (pseudocode)

```javascript
// In renderDetail(t) — after AI Fraud Detection section:
async function renderGraphSection(accountId) {
    try {
        const res = await fetch(`/api/v1/graph/risk/${accountId}`);
        if (!res.ok) return ''; // fail-silent if Neo4j is down
        const data = await res.json();
        return buildGraphSectionHTML(data.graph_features, data.patterns);
    } catch {
        return ''; // fail-open: section simply doesn't appear
    }
}
```

> [!TIP]
> **Graceful degradation**: If Neo4j is unreachable, the graph section simply doesn't render — the rest of the detail panel works exactly as before. No error messages, no broken UI.

---

## Files Changed for UI

| File | Changes |
|---|---|
| `src/api/aml_monitor.html` | New tab, stat card, detail section, D3.js graph, CSS |
| `src/api/main.py` | 3 new graph API endpoints (backend) |
| `src/api/models.py` | Pydantic response models for graph endpoints |
