set -x
curl -sS -m 40 -A 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/130 Safari/537.36' -o r.txt -w '%{http_code}\n' 'https://www.consumerfinance.gov/data-research/consumer-complaints/search/api/v1/?size=2&has_narrative=true&sort=created_date_desc'
head -c 1500 r.txt; echo
curl -sSI -m 30 https://files.consumerfinance.gov/ccdb/complaints.json.zip | head -5
