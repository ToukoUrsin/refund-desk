FROM node:22-slim AS swy
WORKDIR /w
RUN npm pack swytchcode-cli-linux-x64@2.28.5 >/dev/null && tar xzf swytchcode-cli-linux-x64-2.28.5.tgz

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp/home SWYTCHCODE_BIN=/usr/local/bin/swytchcode
WORKDIR /srv
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates && rm -rf /var/lib/apt/lists/*
COPY app/requirements.txt app/requirements.txt
RUN pip install --no-cache-dir -r app/requirements.txt pyyaml
COPY --from=swy /w/package/bin/swytchcode /usr/local/bin/swytchcode
# The similarity index is rebuilt from the committed complaint extract so it matches this scikit-learn version.
COPY data/out/bank.jsonl.gz data/out/bank.jsonl.gz
COPY data/out/eval600.jsonl data/out/confirm400.jsonl /srv/heldout/
COPY data/scripts/build_index.py data/scripts/build_index.py
COPY data/scripts/trim_bundle.py data/scripts/trim_bundle.py
RUN python data/scripts/build_index.py data/out/bank.jsonl.gz app/index && rm -rf data/out
COPY .swytchcode .swytchcode
# Ship only the Stripe methods the app enables, so each swytchcode exec parses about 1 MB instead of 4.4 MB.
RUN python data/scripts/trim_bundle.py .swytchcode/integrations/Stripe/stripe/2026-06-24.dahlia/wrekenfile.yaml /tmp/w.yaml stripe.payment_intent.create stripe.payment_intent.create1 stripe.payment_intent.get stripe.refund.create6 stripe.refund.list stripe.customer.delete && mv /tmp/w.yaml .swytchcode/integrations/Stripe/stripe/2026-06-24.dahlia/wrekenfile.yaml && rm -rf data
COPY app app
COPY attacks attacks
COPY policy-pack policy-pack
# Every prediction behind every number on the page, served read-only under /eval/ so anyone can recount them.
COPY eval app/static/eval
RUN mv /srv/heldout app/static/eval/heldout
COPY start.sh /start.sh
EXPOSE 8080
CMD ["/start.sh"]
