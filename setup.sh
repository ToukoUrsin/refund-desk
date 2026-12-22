#!/usr/bin/env bash
# One command: ./setup.sh
# Installs the Swytchcode CLI and the Python deps, links this project to your Swytchcode workspace, saves the policy pack there,
# connects Stripe (a TEST key) and, if you want alert emails, Gmail (send-only is enough), and tells you how to start the desk and run the attacks.
set -euo pipefail
cd "$(dirname "$0")"
say() { printf '\n\033[1m%s\033[0m\n' "$*"; }

say "1/7  Swytchcode CLI"
if ! command -v swytchcode >/dev/null 2>&1; then npm install -g swytchcode@2.28.5; fi
swytchcode --version

say "2/7  Python deps (in .venv)"
python3 -m venv .venv
. .venv/bin/activate
pip install -q -r app/requirements.txt pyyaml

say "3/7  Sign in to Swytchcode (opens a browser link). Policies can only be saved while signed in."
swytchcode whoami 2>/dev/null | grep -q "user session" || swytchcode login
read -rp "Workspace name for this agent [refund-desk]: " WS || true; WS=${WS:-refund-desk}
swytchcode workspace use "$WS" 2>/dev/null || swytchcode workspace use "$WS" --create

say "4/7  Save the policy pack to the workspace"
cp policy-pack/refund-desk.policies.json .swytchcode/integrations/policies.json
echo "Warnings about metadata fields below are expected: Stripe's metadata takes any field name. What counts is '21 test(s) passed'."
REFUND_DESK_REVIEWER=reviewer REFUND_DESK_CHECKOUT=checkout swytchcode policy validate
swytchcode exec stripe.refund.list --param limit=1 --dry-run >/dev/null   # a signed-in call saves the file to the workspace

say "5/7  Connect Stripe (use a TEST key: sk_test_...)"
if swytchcode whoami | grep -Eq "Stripe +not set"; then swytchcode auth connect stripe; fi

say "6/7  Gmail, for alert emails (optional: without it every alert is written and recorded, not mailed)"
read -rp "Connect Gmail now? Tick only 'Send email on your behalf'. [y/N]: " GM || true
if [[ "${GM:-n}" =~ ^[Yy] ]]; then swytchcode auth connect gmail --library gmail || echo "Gmail not connected; run this later: swytchcode auth connect gmail --library gmail"; fi

say "Building the complaint desk's index (about a minute)"
[ -f app/index/clf.joblib ] || python data/scripts/build_index.py data/out/bank.jsonl.gz app/index

say "7/7  Done. Create an API key in the Swytchcode dashboard, then:"
cat <<'EOF'
  export SWYTCHCODE_TOKEN=swy_key_...        # the running agent uses an API key: policies are read-only for it
  export ALERT_TO=you@example.com            # where block alerts go (only with Gmail connected)
  export ADAPTION_API_KEY=...                # only for the complaint desk's model calls
  . .venv/bin/activate
  python attacks/run.py                      # all 16 attacks, live; exit code 0 if every one does what it expects
  cd app && uvicorn server:app --port 8080   # the attack lab and the desk at http://localhost:8080
EOF
