"""Diagnostic: find switchTab, tab mechanisms and customer_id in the API"""
import re

# Check HTML for tab mechanism
with open("src/api/aml_monitor.html", "r", encoding="utf-8") as f:
    lines = f.readlines()

print("=== switchTab / tab-view references ===")
for i, l in enumerate(lines, 1):
    if any(x in l for x in ["switchTab", "tab-monitor", "tab-view", "display:none", "data-tab"]):
        print(i, repr(l[:110]))

print("\n=== recent-transactions endpoint in main.py ===")
with open("src/api/main.py", "r", encoding="utf-8") as f:
    mlines = f.readlines()
for i, l in enumerate(mlines, 1):
    if "recent" in l.lower() and ("transaction" in l.lower() or "customer_id" in l.lower()):
        print(i, repr(l[:120]))
