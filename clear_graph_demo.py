import sys; sys.path.insert(0,'src')
from fraud_detection.graph_db import _run

# Delete all GDEMO SENT relationships
result = _run("MATCH ()-[r:SENT]->() WHERE r.tx_id STARTS WITH 'GDEMO' DELETE r RETURN count(r) AS deleted")
print("SENT rels deleted:", result)

# Clean up account nodes that now have no relationships
result2 = _run("""
MATCH (a:Account)
WHERE NOT (a)-[:SENT]-() AND NOT ()-[:SENT]->(a)
DELETE a
RETURN count(a) AS deleted
""")
print("Orphan account nodes cleaned:", result2)
