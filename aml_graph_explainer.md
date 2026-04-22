# AML Graph Network — Full Explainer

## What Is the Graph Network?

Traditional fraud detection looks at **one transaction in isolation** — it asks *"is this single transaction suspicious?"*

The graph network does something fundamentally different. It maps **relationships** between accounts, devices, and IP addresses over time and asks *"does this account sit inside a suspicious network of connections?"*

> Money laundering almost never happens in one transaction.  
> It is a **process** — a chain of accounts, transfers, and timing designed to disguise the origin of dirty money.  
> The graph exposes that chain.

---

## The Graph Network Tab — What You're Looking At

Each **node** (dot) in the graph represents an entity:

| Node Colour | What It Is |
|---|---|
| 🩵 **Cyan (large)** | The **focus account** — the customer you loaded |
| 🔵 **Blue** | Other **accounts** (customers/counterparties) |
| 🟣 **Purple** | **Devices** (phone, app instance) linked to transactions |
| 🟢 **Green** | **IP addresses** used during transactions |

Each **line** (edge) between nodes represents a **transaction relationship** — money moved between those two entities.

**The more connections a node has, the more central it is to a potential laundering network.**

---

## The Account Risk Profile — Every Score Explained

### 🔢 Graph Risk Score (the big number, e.g. `0.05`)

This is a **composite score from 0.0 to 1.0** that summarises how structurally suspicious this account is based purely on its network position and behaviour — **not the transaction amount, not ML models** — just the graph topology.

| Score Range | Interpretation |
|---|---|
| `0.00 – 0.30` | 🟢 **Low** — Normal network behaviour |
| `0.30 – 0.60` | 🟡 **Medium** — Warrants monitoring |
| `0.60 – 0.80` | 🟠 **High** — Likely involved in suspicious network activity |
| `0.80 – 1.00` | 🔴 **Critical** — Strong graph-based evidence of laundering |

**CUST000097 at 0.05 = very low graph risk.** Its network looks clean — not many inbound connections, no cycles, no shared infrastructure.

---

### 📊 The Individual Metrics

#### `Degree In` — How many accounts send money **TO** this account
- **Low (0–3):** Normal — most people receive from a few sources (employer, family)
- **High (10+):** Suspicious — who is sending you money from this many sources? Classic **smurfing** (many people depositing small amounts into one account to aggregate cash)
- **CUST000097: 0** — Nobody is sending this customer money. It only sends out.

#### `Degree Out` — How many accounts this account sends money **TO**
- **Low (1–3):** Normal
- **High (8+):** Could indicate **layering** — fanning money out to many accounts to make tracing harder
- **CUST000097: 8** — Sends to 8 different accounts. Worth watching but not alarming on its own.

#### `Counterparties` — Total unique accounts this customer has transacted with
- Distinct from degree — this counts unique people, not transaction count
- **CUST000097: 8** — matches Degree Out, meaning all outgoing to different people

#### `Shared Devices` — Number of **other accounts** that used the **same device**
- **0 = clean.** The device is only associated with this one customer.
- **High (3+) = red flag.** Multiple accounts on one device = **synthetic identity fraud** or a **money mule controller** running many fake accounts from one phone.

#### `Shared IPs` — Number of other accounts that transacted from the **same IP address**
- Same concept as devices but for network location
- **0 = clean.** High = coordinated fraud ring operating from one location (e.g. a fraud farm)

#### `Chain Depth` — How many "hops" money travels through connected accounts
- Depth 1 = A → B (one transfer)
- Depth 3 = A → B → C → D (layering across 3 accounts)
- **CUST000097: 1** — Money stops after one hop. Low layering risk.
- **High depth (4+)** = classic **layering** to make tracing the origin harder

#### `24h Volume` — Total ZWL/USD moved in the last 24 hours
- **CUST000097: $35,490** — This is the raw amount. Context matters: is this normal for this customer's profile? Compared to their usual behaviour?
- High volume + high other scores = **urgent investigation trigger**

---

### 🚨 The Boolean Flags

#### `Cycle Detected ✓` (green tick = NONE detected)
- A **cycle** means: A → B → C → A — money flows in a circle and returns to the origin
- This is the defining signature of **round-tripping** — a classic AML technique where you send money out and receive it back to simulate legitimate business activity
- **Green tick ✓ = no cycle = clean.** A ⚠️ warning here is serious.

#### `Rapid Fan-In ✓` (green tick = NONE detected)
- **Fan-in** = many accounts sending to one in a short time window
- Rapid fan-in = the smurfing indicator — structuring many small deposits to aggregate under reporting thresholds
- **Green tick ✓ = clean.**

---

## Active Patterns — The Three AML Typologies This System Detects

### 1. 🔄 Round-Tripping
**What it is:** Money leaves Account A, passes through B and C, then returns to A — creating the appearance of legitimate income.

**Real-world use:** A Zimbabwean businessman sends $50k to a shell company in Dubai, which invoices him back for "consulting services," and the $50k returns as "revenue" — now clean.

**How the graph catches it:** Cycle detection in the transaction graph.

---

### 2. 🐜 Smurfing (Structuring)
**What it is:** One large sum of dirty money is broken into many small amounts and deposited by multiple people ("smurfs") into many accounts, then aggregated.

**Real-world use:** A drug dealer has $100,000 in cash. 20 people each deposit $5,000 into different mobile money accounts. All 20 accounts then transfer to one central account.

**How the graph catches it:** High `Degree In` + `Rapid Fan-In` flag — one account receiving from many in a short window.

---

### 3. 🔗 Layering Chain
**What it is:** Money passes through a long chain of accounts to create distance between the origin (dirty money) and the destination (clean money).

**Real-world use:** Proceeds of corruption at Account A are sent to B, then B to C, then C to D, then D withdraws as "salary." By hop 4, the paper trail is complex enough that a manual auditor gives up.

**How the graph catches it:** High `Chain Depth` + multiple intermediate nodes between origin and destination.

---

## How to Investigate — A Practical Workflow

```
1. Load an account ID into the Graph Network search box
2. Look at the Graph Risk Score:
   - Below 0.30 → probably fine, move on
   - 0.30–0.60 → check the patterns and chain depth
   - Above 0.60 → open a case, escalate

3. Check the visual graph:
   - Is the focus node (cyan) at the CENTER of many connections? = Aggregator
   - Does the graph show a clear LINEAR CHAIN? = Layering
   - Does the graph show a CIRCULAR PATH back to the origin? = Round-tripping

4. Cross-reference with the ML scores in the Monitor tab:
   - Graph Risk Score (structural) + LightGBM fraud confidence (behavioural) together = strongest signal
   - High graph score + high LGB% = open an alert immediately

5. Click on individual account nodes to pull their own risk profiles
   - Trace the chain: which node introduced the money? Where did it go?
```

---

## Reading CUST000097 Specifically

| Metric | Value | Verdict |
|---|---|---|
| Graph Risk Score | 0.05 | 🟢 Very low risk |
| Degree In | 0 | Normal — no inbound |
| Degree Out | 8 | Slightly elevated but not alarming |
| Counterparties | 8 | Matches out-degree |
| Shared Devices | 0 | Clean |
| Shared IPs | 0 | Clean |
| Chain Depth | 1 | No layering |
| 24h Volume | $35,490 | Monitor over time |
| Cycle | None | Clean |
| Fan-In | None | Clean |
| Active Patterns | None | **No laundering patterns detected** |

**Conclusion:** CUST000097 shows no structural indicators of money laundering at the graph level. The only thing to watch is the 8 outbound counterparties — if that number grows sharply or if one of those 8 accounts has a high graph risk score themselves, revisit.

---

## The Key Insight

> A single transaction tells you *what happened.*  
> The graph tells you *why it happened and who orchestrated it.*

Money launderers are sophisticated — they design individual transactions to look legitimate. But they cannot easily disguise the **network structure** they need to move money at scale. That structure — the patterns, the cycles, the chains — is what the graph exposes.
