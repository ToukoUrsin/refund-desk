#!/usr/bin/env python3
"""Stats from a public mirror of the CFPB Consumer Complaint Database (narratives were public until 2026-08-14)."""
import duckdb, json, sys, urllib.request, os
URL = sys.argv[1]
p = "mirror.parquet"
if not os.path.exists(p):
    urllib.request.urlretrieve(URL, p)
con = duckdb.connect()
cols = [r[0] for r in con.execute(f"describe select * from '{p}'").fetchall()]
print("cols", cols)
def q(s): return con.execute(s).fetchall()
narr = [c for c in cols if 'narrative' in c.lower()][0]
date = [c for c in cols if c.lower().startswith('date') and 'received' in c.lower()][0]
resp = [c for c in cols if c.lower() in ('company_response','company response to consumer','company_response_to_consumer')][0]
comp = [c for c in cols if c.lower()=='company'][0]
out = {"cols": cols}
out["range"] = q(f'select min("{date}"), max("{date}"), count(*) from \'{p}\'')
out["narr_by_month"] = q(f'select substr(cast("{date}" as varchar),1,7) m, count(*) from \'{p}\' where "{narr}" is not null and length("{narr}")>0 group by 1 order by 1 desc limit 30')
out["resp_mix"] = q(f'select "{resp}", count(*) from \'{p}\' where "{narr}" is not null and length("{narr}")>0 and cast("{date}" as varchar) >= \'2024-01-01\' group by 1 order by 2 desc')
out["companies"] = q(f'''select "{comp}", count(*) n,
   sum(case when "{resp}"='Closed with monetary relief' then 1 else 0 end) mon,
   sum(case when "{resp}"='Closed with non-monetary relief' then 1 else 0 end) nonmon,
   sum(case when "{resp}"='Closed with explanation' then 1 else 0 end) expl
   from '{p}' where "{narr}" is not null and length("{narr}")>0 and cast("{date}" as varchar) >= '2024-01-01'
   group by 1 order by n desc limit 150''')
json.dump(out, open("../out/mirror_stats.json","w"), indent=1, default=str)
print(out["range"]); print(out["narr_by_month"][:8])
