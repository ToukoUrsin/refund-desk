#!/usr/bin/env python3
"""Print the AutoScientist run status (python autoscientist_status.py RUN_ID)."""
import json, sys
from adaption import Adaption
c = Adaption()
r = c.autoscientist.get(sys.argv[1])
d = r.model_dump() if hasattr(r, "model_dump") else r
print(json.dumps(d, default=str, indent=1)[:4000])
