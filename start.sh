#!/bin/sh
# Swytchcode's local credential store (Stripe test key + the Gmail connection, encrypted with credkey) arrives as two Fly secrets and is
# written to $HOME/.swytchcode; the policies are fetched from the workspace (signed) on the first call. Then the web app starts.
mkdir -p "$HOME/.swytchcode" && chmod 700 "$HOME/.swytchcode"
cd /srv
if [ -n "$SWY_CREDKEY_B64" ] && [ -n "$SWY_CREDDB_B64" ]; then
  printf '%s' "$SWY_CREDKEY_B64" | base64 -d > "$HOME/.swytchcode/credkey"
  printf '%s' "$SWY_CREDDB_B64" | base64 -d > "$HOME/.swytchcode/credentials.db"
  chmod 600 "$HOME/.swytchcode/credkey" "$HOME/.swytchcode/credentials.db"
  echo "swytchcode: credential store written"
elif [ -n "$STRIPE_SECRET_KEY" ]; then
  (printf '%s' "$STRIPE_SECRET_KEY" | swytchcode auth connect stripe >/dev/null 2>&1 && echo "swytchcode: stripe connected" || echo "swytchcode: stripe connect failed") &
fi
# The web app starts without the Stripe key or the credential store in its environment: only Swytchcode's store holds them.
cd /srv/app && exec env -u STRIPE_SECRET_KEY -u SWY_CREDKEY_B64 -u SWY_CREDDB_B64 uvicorn server:app --host 0.0.0.0 --port 8080 --proxy-headers --forwarded-allow-ips='*'
