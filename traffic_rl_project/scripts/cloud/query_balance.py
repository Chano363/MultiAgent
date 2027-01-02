"""Read-only: query Alibaba Cloud account balance (no billing, no provisioning)."""
import json
import os
from pathlib import Path

from aliyunsdkcore.client import AcsClient
from aliyunsdkbssopenapi.request.v20171214.QueryAccountBalanceRequest import (
    QueryAccountBalanceRequest,
)

p = Path(os.path.expanduser("~")) / ".aliyun_ak.txt"
lines = [ln.strip() for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]
client = AcsClient(lines[0], lines[1], "cn-hangzhou")

req = QueryAccountBalanceRequest()
resp = json.loads(client.do_action_with_exception(req))
print(json.dumps(resp.get("Data", resp), ensure_ascii=False, indent=2))
