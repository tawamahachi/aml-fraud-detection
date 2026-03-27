import io

with open('src/api/aml_monitor.html', 'r', encoding='utf-8') as f:
    text = f.read()

target = """                    ${
                        t.is_flagged || t.is_blocked
                            ? '<button class="action-btn success" onclick="submitDecision(\\'APPROVE\\')">Approve</button><button class="action-btn danger" onclick="submitDecision(\\'BLOCK\\')">Block</button>'
                            : ""
                    }"""

replacement = """                    ${
                        t.manual_decision
                            ? `<span style="color:var(--cyan); font-size:12px; margin-right:auto; padding: 8px 0; font-weight: 500;">Actioned by ${t.manual_decision.reviewed_by} (${t.manual_decision.decision})</span>`
                            : (t.is_flagged || t.is_blocked)
                                ? '<button class="action-btn success" onclick="submitDecision(\\'APPROVE\\')">Approve</button><button class="action-btn danger" onclick="submitDecision(\\'BLOCK\\')">Block</button>'
                                : ""
                    }"""
                    
# account for possible carriage returns line endings in windows
target = target.replace('\n', '\r\n')
replacement = replacement.replace('\n', '\r\n')

if target not in text:
    target = target.replace('\r\n', '\n')
    replacement = replacement.replace('\r\n', '\n')

res = text.replace(target, replacement)

with open('src/api/aml_monitor.html', 'w', encoding='utf-8') as f:
    f.write(res)
    
print("Replaced:", target in text)
