#!/usr/bin/env bash
# One case against Swytchcode's default Stripe rules, in a fresh Swytchcode project that is not linked to your workspace.
#   ./try.sh before raise-after-create      (the default rules)
#   ./try.sh after  raise-after-create      (with the six rules of stripe-fixes.yaml added)
# Cases: raise-after-create, many-small-charges, subscription-charge, customer-credit. Needs swytchcode, git, python3 with pyyaml, and
# Stripe connected in Swytchcode with a TEST key (../../setup.sh does all of it).
set -euo pipefail
LABEL=${1:?before or after}; CASE=${2:?case}
HERE="$(cd "$(dirname "$0")" && pwd)"; ROOT="$(cd "$HERE/../.." && pwd)"; SWY="${SWYTCHCODE_BIN:-swytchcode}"
T="$(mktemp -d)"
git clone -q https://github.com/swytchcodehq/agent-policies "$T/agent-policies"
git -C "$T/agent-policies" checkout -q af6a38e1f6efbc42f32d509c21cfdadd0600132e
[ "$LABEL" = after ] && git -C "$T/agent-policies" apply "$HERE/agent-policies.patch"
mkdir "$T/project" && cp -r "$ROOT/.swytchcode" "$T/project/" && rm -f "$T/project/.swytchcode/workspace.json"
python3 - "$T/project/.swytchcode/tooling.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1])); d.pop("workspace", None)   # not linked: the policies.json below is what gets enforced
json.dump(d, open(sys.argv[1], "w"))
PY
python3 "$HERE/translate.py" "$T/agent-policies/providers/stripe/policies.yaml" "$HERE/ids.json" > "$T/project/.swytchcode/integrations/policies.json"
cd "$T/project"
for m in payment_intent.create payment_intent.create1 confirm.create customer.create customer.create1 product.create subscription.create2 invoice.get \
  credit_note.create balance_transaction.create; do "$SWY" add method "stripe.$m" >/dev/null; done
"$SWY" policy validate
python3 "$HERE/run.py" "$T/project" "try-$LABEL" "$CASE"
