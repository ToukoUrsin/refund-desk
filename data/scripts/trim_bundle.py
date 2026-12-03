#!/usr/bin/env python3
"""Trim the Stripe Wrekenfile bundle to the methods the app enables (tooling.json) and the structs they use, so each
swytchcode exec parses ~100 KB instead of 4.4 MB (the 512 MB Fly machine runs several execs at once).
python trim_bundle.py SRC_YAML DST_YAML METHOD_ID..."""
import re, sys, yaml
src, dst, keep = sys.argv[1], sys.argv[2], sys.argv[3:]
d = yaml.safe_load(open(src))
methods = {k: v for k, v in d["METHODS"].items() if k in keep}
structs = d.get("STRUCTS") or {}
names = set(structs)
need, todo = set(), [yaml.safe_dump(methods)]
while todo:
    text = todo.pop()
    for tok in set(re.findall(r"[A-Za-z0-9_.\-]+", text)):
        if tok in names and tok not in need:
            need.add(tok); todo.append(yaml.safe_dump(structs[tok]))
out = {k: v for k, v in d.items() if k not in ("METHODS", "STRUCTS")}
out["METHODS"] = methods
out["STRUCTS"] = {k: structs[k] for k in structs if k in need}
yaml.safe_dump(out, open(dst, "w"), sort_keys=False, allow_unicode=True, width=10**6)
print(len(methods), "methods", len(out["STRUCTS"]), "structs")
