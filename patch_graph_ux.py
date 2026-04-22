"""
patch_graph_ux.py — Improves the Graph Network tab UX:
  1. Updates search placeholder to say "Account ID (e.g. ACC-001)"
  2. Adds quick-load buttons for the 3 seeded accounts that have AML patterns
"""
import os

HTML_PATH = os.path.join(os.path.dirname(__file__), "src", "api", "aml_monitor.html")

with open(HTML_PATH, "r", encoding="utf-8") as f:
    content = f.read()

changes = 0

# 1. Fix placeholder text
OLD_PLACEHOLDER = 'placeholder="Enter account ID\u2026" class="search-input" style="width:220px;"'
NEW_PLACEHOLDER = 'placeholder="Account ID (e.g. ACC-001, CUST000123)" class="search-input" style="width:220px;"'

if OLD_PLACEHOLDER in content:
    content = content.replace(OLD_PLACEHOLDER, NEW_PLACEHOLDER, 1)
    changes += 1
    print("[OK] Placeholder updated")
else:
    print("[SKIP] Placeholder already updated or not found")

# 2. Add "Seeded test accounts" quick-buttons right after the Load Graph button
OLD_BTN = 'Load Graph</button>'
SEED_BTNS = (
    'Load Graph</button>'
    '<span style="font-size:0.65rem;color:var(--text-muted);white-space:nowrap;">Quick load:</span>'
    '<button class="pill-btn" style="font-size:0.62rem;padding:3px 8px;background:rgba(45,212,191,.12);color:var(--cyan);border:1px solid var(--cyan);" onclick="openGraphForAccount(\'ACC-001\')">ACC-001 &#8635;</button>'
    '<button class="pill-btn" style="font-size:0.62rem;padding:3px 8px;background:rgba(244,63,94,.10);color:var(--orange);border:1px solid var(--orange);" onclick="openGraphForAccount(\'ACC-009\')">ACC-009 &#128021;</button>'
    '<button class="pill-btn" style="font-size:0.62rem;padding:3px 8px;background:rgba(168,85,247,.12);color:var(--magenta);border:1px solid var(--magenta);" onclick="openGraphForAccount(\'ACC-004\')">ACC-004 &#128279;</button>'
)

if OLD_BTN in content and "Quick load:" not in content:
    content = content.replace(OLD_BTN, SEED_BTNS, 1)
    changes += 1
    print("[OK] Quick-load buttons added")
else:
    print("[SKIP] Quick-load buttons already present or Load Graph button not found")

with open(HTML_PATH, "w", encoding="utf-8") as f:
    f.write(content)

print(f"Done — {changes} change(s) applied to aml_monitor.html")
