#!/bin/sh
# Connect the Stripe test key to Swytchcode inside the container (the CLI reads provider keys from its own
# encrypted store, not from env), then start the web app. The connect runs beside the server so the page is up at once.
mkdir -p "$HOME"
cd /srv
if [ -n "$STRIPE_SECRET_KEY" ]; then
  (printf '%s' "$STRIPE_SECRET_KEY" | swytchcode auth connect stripe >/dev/null 2>&1 && echo "swytchcode: stripe connected" || echo "swytchcode: stripe connect failed") &
fi
# The web app starts without the Stripe key in its environment: only Swytchcode's store holds it.
cd /srv/app && exec env -u STRIPE_SECRET_KEY uvicorn server:app --host 0.0.0.0 --port 8080 --proxy-headers --forwarded-allow-ips='*'
