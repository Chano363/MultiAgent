---
description: Independent methodologist design review (child session, agent=methodologist, design-only packet)
agent: methodologist
subagent: true
---

Packet root: $1
If $1 is empty use `C:/Users/chano/AppData/Local/Temp/opencode/review_packet_claims_current`.

Read ONLY `<packet root>/methodologist/`. Do not run shell or read outside that directory. Review the design-only packet for whether it can answer its primary questions, missing controls, pre-registered criteria, stopping, common coverage, and safety/completion gates. Return ONLY JSON per the methodologist agent contract (role methodologist, packet_id from packet_meta.json).
