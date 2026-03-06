"""Test OFAC and EU parser fixes."""
import xml.etree.ElementTree as ET
import re

def strip_ns(xml_content):
    return re.sub(r'\s+xmlns(?::\w+)?="[^"]*"', '', xml_content)

# ─── Test OFAC SDN ───────────────────────────────────────────────────
print("=" * 60)
print("Testing OFAC SDN parser...")
try:
    with open('data/sanctions_lists/OFAC_SDN_raw.xml', 'r', encoding='utf-8') as f:
        ofac_xml = f.read()

    ofac_clean = strip_ns(ofac_xml)
    root = ET.fromstring(ofac_clean)
    entries = root.findall('.//sdnEntry')
    print(f"  ✅ OFAC SDN entries found: {len(entries)}")

    e = entries[0]
    last = e.find('lastName')
    first = e.find('firstName')
    sdn_type = e.find('sdnType')
    print(f"  First entry: lastName={last.text if last is not None else 'N/A'}, "
          f"firstName={first.text if first is not None else 'N/A'}, "
          f"sdnType={sdn_type.text if sdn_type is not None else 'N/A'}")
except Exception as ex:
    print(f"  ❌ Error: {ex}")

# ─── Test EU Sanctions ───────────────────────────────────────────────
print()
print("=" * 60)
print("Testing EU Sanctions parser...")
try:
    with open('data/sanctions_lists/EU_SANCTIONS_raw.xml', 'r', encoding='utf-8') as f:
        eu_xml = f.read()

    eu_clean = strip_ns(eu_xml)
    root = ET.fromstring(eu_clean)
    entities = root.findall('.//sanctionEntity')
    print(f"  ✅ EU sanctionEntity elements: {len(entities)}")

    parsed = 0
    for ent in entities[:5]:
        name_alias = ent.find('.//nameAlias')
        if name_alias is not None:
            whole_name = name_alias.get('wholeName', '').strip()
            subject_type = ent.find('.//subjectType')
            stype = subject_type.get('classificationCode', '') if subject_type is not None else ''
            print(f"    name={whole_name[:50]}, type={stype}")
            parsed += 1
    print(f"  Parsed sample: {parsed} entries shown")
except Exception as ex:
    print(f"  ❌ Error: {ex}")

# ─── Test OFAC CONSOLIDATED ─────────────────────────────────────────
print()
print("=" * 60)
print("Testing OFAC CONSOLIDATED parser...")
try:
    with open('data/sanctions_lists/OFAC_CONSOLIDATED_raw.xml', 'r', encoding='utf-8') as f:
        con_xml = f.read()

    con_clean = strip_ns(con_xml)
    root = ET.fromstring(con_clean)
    entries = root.findall('.//sdnEntry')
    print(f"  ✅ OFAC CONSOLIDATED entries: {len(entries)}")
except Exception as ex:
    print(f"  ❌ Error: {ex}")

print()
print("=" * 60)
print("All tests done.")
