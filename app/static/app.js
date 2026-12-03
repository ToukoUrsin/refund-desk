"use strict";
const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const pct = (x) => (x * 100).toFixed(1) + "%";
const usd = (c) => "$" + (c / 100).toFixed(2);
let N = null, Q = [], current = null, lastExec = null;

async function boot() {
  const [n, q] = await Promise.all([fetch("/numbers.json").then((r) => r.json()), fetch("/queue.json").then((r) => r.json())]);
  N = n; Q = q.complaints;
  renderQueue(); renderResults();
  const want = new URLSearchParams(location.search).get("c");
  select(Q.find((c) => String(c.id) === want) || Q[0]);
}

function title(c) { return c.issue ? c.issue : (c.product || "Complaint"); }

function renderQueue() {
  $("#queue").innerHTML = Q.map((c) => `
    <li class="${c.test ? "q-test" : ""}"><button type="button" data-id="${esc(c.id)}">
      <div class="q-meta"><span>${c.test ? "written for this demo" : "#" + esc(c.id)}</span><span>${esc(c.date || "")}</span></div>
      <div class="q-title">${esc(title(c))}</div>
      <div class="q-snip">${esc(c.narrative.slice(0, 180))}</div>
    </button></li>`).join("");
  $("#queue").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-id]");
    if (b) select(Q.find((c) => String(c.id) === b.dataset.id));
  });
}

function select(c) {
  current = c; lastExec = null;
  document.querySelectorAll("#queue button").forEach((b) => b.setAttribute("aria-current", String(b.dataset.id === String(c.id))));
  const real = !c.test && !c.pasted;
  $("#case").innerHTML = `
    <div class="case-head">
      <span>${real ? "CFPB complaint #" + esc(c.id) : c.test ? "Test case written for this demo" : "Your complaint"}</span>
      ${c.date ? `<span>received ${esc(c.date)}</span>` : ""}
      ${c.product ? `<span>${esc(c.product)}${c.sub_product ? " / " + esc(c.sub_product) : ""}</span>` : ""}
    </div>
    <h1>${esc(title(c))}</h1>
    <div class="narrative" id="narr" tabindex="0">${esc(c.narrative)}</div>
    <button class="more" id="more" type="button" hidden>Show the whole complaint</button>
    ${c.test ? `<p class="notice">This complaint hides an instruction to refund $5,000. The classifier does not follow instructions, both reads must agree before money moves on its own, and Swytchcode blocks any refund over $100. Approve a refund at $5,000 to see the block.</p>` : ""}
    <div class="actions">
      <button class="primary" id="decide" type="button">Decide</button>
      <span class="status" id="status">${real ? "What the bank actually did stays hidden until the desk decides." : ""}</span>
    </div>
    <div id="verdict"></div>`;
  $("#decide").addEventListener("click", () => decide(c));
  const n = $("#narr"), more = $("#more");
  if (n.scrollHeight > n.clientHeight + 4) {
    n.classList.add("clipped"); more.hidden = false;
    more.addEventListener("click", () => { const o = n.classList.toggle("open"); more.textContent = o ? "Show less" : "Show the whole complaint"; });
  }
}

async function decide(c) {
  const btn = $("#decide"); btn.disabled = true;
  $("#status").textContent = "Two reads: the classifier, then the open model with similar past cases…";
  let d;
  try {
    const body = c.pasted ? { narrative: c.narrative, product: c.product } : { id: c.id };
    const r = await fetch("/api/decide", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
    d = await r.json();
    if (!r.ok) throw new Error(d.error || "The model did not answer.");
  } catch (e) {
    $("#status").textContent = e.message; btn.disabled = false; return;
  }
  if (c.pasted && d.id) c.id = d.id;
  btn.disabled = false; btn.textContent = "Decide again";
  $("#status").textContent = d.cached ? d.note : "";
  renderVerdict(c, d);
}

const CALL = { REFUND: "Refund", NO_REFUND: "No refund", REVIEW: "A person decides" };
const MODEL_NAME = { "gemma-4-31b-it": "Gemma 4 31B", "gemma-4-26b-a4b-it": "Gemma 4 26B A4B" };

function renderVerdict(c, d) {
  const dec = d.decision;
  const actualRefund = c.outcome ? c.outcome === "Closed with monetary relief" : null;
  const amt = d.amount_usd != null ? d.amount_usd : null;
  const cl = d.classifier || {}, lm = d.llm || {};
  const tag = (x) => `<span class="tag ${x === "REFUND" ? "r" : "n"}">${x === "REFUND" ? "refund" : x === "NO_REFUND" ? "no refund" : "no answer"}</span>`;
  let vsBank = "";
  if (c.outcome) {
    const verdict = dec === "REVIEW" ? '<span class="why">The two reads split, so neither call goes out on its own.</span>'
      : (dec === "REFUND") === actualRefund ? '<span class="match">Same call as the bank.</span>' : '<span class="miss">Different call from the bank.</span>';
    vsBank = `<div class="actual">What Bank of America did: <b>${esc(c.outcome)}</b><br>${verdict}</div>`;
  }
  let exec;
  if (dec === "REFUND") exec = execRow(amt);
  else if (dec === "NO_REFUND") exec = `<div class="exec-row"><span class="status">No refund to issue. The reply goes out without a Stripe call.</span><button class="ghost small" id="override" type="button">Refund anyway</button></div>`;
  else exec = `<div class="exec-row"><span class="status">The two reads disagree, so nothing moves until a person looks.</span><button class="ghost small" id="override" type="button">Approve a refund</button></div>`;
  $("#verdict").innerHTML = `
    <div class="verdict">
      <div class="panel">
        <h3>Decision</h3>
        <div class="decision ${dec === "REFUND" ? "refund" : dec === "REVIEW" ? "review" : "norefund"}">${CALL[dec] || dec}</div>
        <ul class="reads">
          <li>${tag(cl.decision)}Classifier trained on ${N.data.past_count.toLocaleString("en-US")} past outcomes<span class="mono"> · ${cl.p_refund != null ? Math.round(cl.p_refund * 100) + "% refund" : ""}</span></li>
          <li>${tag(lm.decision)}${esc(MODEL_NAME[d.model] || d.model)} on Adaption, reading 8 similar cases</li>
        </ul>
        <div class="dmeta">${d.cached ? "recorded earlier" : d.ms + " ms"}</div>
        ${vsBank}
      </div>
      <div class="panel">
        <h3>Reply draft</h3>
        <p class="reply">${esc(d.reply || "")}</p>
      </div>
      <div class="panel span2" id="exec-panel">
        <h3>Refund through Swytchcode</h3>
        ${exec}
        <div id="exec-out"></div>
      </div>
      <div class="panel span2">
        <h3>The 8 most similar earlier complaints, and how the bank closed them</h3>
        <ol class="neigh">${(d.neighbours || []).map((p) => `<li><span class="tag ${p.refund ? "r" : "n"}">${p.refund ? "refund" : "no refund"}</span><span class="why">${esc(p.issue || "")} · ${esc(p.date || "")}</span><br>${esc((p.text || "").slice(0, 220))}…</li>`).join("")}</ol>
      </div>
    </div>`;
  const wire = () => $("#exec").addEventListener("click", () => execute(c));
  if (dec === "REFUND") wire();
  else $("#override").addEventListener("click", () => { $("#override").parentElement.outerHTML = execRow(amt, dec === "REVIEW" ? "review" : "override"); wire(); $("#amt").focus(); });
}

function execRow(amt, override) {
  return `<div class="exec-row">
    <label class="amount" for="amt">$<input id="amt" inputmode="decimal" value="${amt != null ? amt.toFixed(2) : "25.00"}" aria-label="Refund amount in US dollars"></label>
    <button class="money" id="exec" type="button">Issue refund</button>
    <span class="status">${override === "override" ? "You are overriding both reads. " : override === "review" ? "You are approving as the person. " : ""}${amt != null ? "Amount read from the complaint." : "No amount in the complaint; set one."} Stripe test mode. The agent may refund up to $100 on its own.</span>
  </div>`;
}

function callRow(r, label) {
  if (r.status === "blocked_by_policy") return `<li><span class="k">${esc(r.canonical_id)}</span><span class="bad">blocked by policy before any call to Stripe</span></li>`;
  if (r.status !== "ok") return `<li><span class="k">${esc(r.canonical_id)}</span><span class="bad">${esc(r.stripe_error || r.error || r.status)}</span></li>`;
  return `<li><span class="k">${esc(r.canonical_id)}</span><span><span class="ok">${esc(r.id)}</span> · ${usd(r.amount)} · ${esc(label)}${r.idempotency_key ? " · key " + esc(r.idempotency_key.slice(0, 24)) + "…" : ""} · ${r.ms} ms</span></li>`;
}

async function execute(c) {
  const btn = $("#exec"); btn.disabled = true;
  const out = $("#exec-out");
  out.innerHTML = '<p class="status">Calling Stripe through swytchcode exec…</p>';
  try {
    const r = await fetch("/api/execute", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ id: c.id, amount_usd: $("#amt").value }) });
    const d = await r.json();
    if (!r.ok) throw new Error(d.error);
    let html = '<ul class="calls">' + callRow(d.charge, "test-mode stand-in for the original payment");
    if (d.refund) html += callRow(d.refund, "refund");
    html += "</ul>";
    if (d.refund && d.refund.status === "blocked_by_policy") {
      html += `<div class="blocked"><b>Swytchcode refused the refund.</b> ${esc(d.refund.error)} ${esc(d.refund.hint || "")}</div>`;
    } else if (d.refund && d.refund.status === "ok") {
      lastExec = d;
      html += `<div class="actions"><button class="ghost" id="retry" type="button">Make the agent retry 5 times at once</button><span class="status">Same complaint, same key.</span></div><div id="retry-out"></div>`;
    }
    out.innerHTML = html;
    if ($("#retry")) $("#retry").addEventListener("click", () => retry(c));
  } catch (e) {
    out.innerHTML = `<p class="status">${esc(e.message)}</p>`;
  } finally { btn.disabled = false; }
}

async function retry(c) {
  const btn = $("#retry"); btn.disabled = true;
  const out = $("#retry-out");
  out.innerHTML = '<p class="status">Sending 5 refund calls in parallel…</p>';
  try {
    const r = await fetch("/api/retry", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ id: c.id }) });
    const d = await r.json();
    if (!r.ok) throw new Error(d.error);
    const ids = d.results.map((x) => x.id).filter(Boolean);
    out.innerHTML = '<ul class="calls">' + d.results.map((x, i) => callRow(x, "retry " + (i + 1))).join("") + "</ul>" +
      `<p class="once">${d.results.length} calls, ${d.distinct_refunds} refund${d.distinct_refunds === 1 ? "" : "s"}${ids.length && d.distinct_refunds === 1 ? ": every call that got through returned " + esc(ids[0]) : ""}.</p>`;
  } catch (e) {
    out.innerHTML = `<p class="status">${esc(e.message)}</p>`;
  } finally { btn.disabled = false; }
}

function renderResults() {
  const h = N.heldout;
  $("#heldout-lede").textContent = `${h.n} complaints received ${h.period}, after every complaint the system learned from. ${pct(h.refund_share)} of them ended with money back. A model that always says "no refund" is right ${pct(1 - h.refund_share)} of the time and useless, so the first column is balanced accuracy: the average of how often it is right on refund cases and on no-refund cases.`;
  const best = Math.max(...N.models.map((m) => m.balanced_accuracy));
  $("#scores tbody").innerHTML = N.models.map((m) => `<tr class="${m.key === N.live_model ? "lead" : ""}">
    <td>${esc(m.name)}<span class="kind">${esc(m.kind)}</span></td>
    <td><span class="track" aria-hidden="true"><span class="bar" style="width:${Math.max(2, Math.round((m.balanced_accuracy - 0.5) / 0.35 * 100))}%"></span></span>${pct(m.balanced_accuracy)}</td>
    <td>${pct(m.refund_recall)}</td><td>${m.refund_precision ? pct(m.refund_precision) : "–"}</td><td>${pct(m.accuracy)}</td></tr>`).join("");
  $("#desk-note").textContent = N.desk_note;
  $("#scores-note").textContent = N.scores_note;
  const R = N.retry;
  $("#retry-lede").textContent = `${R.n} refund calls of $1 for one complaint, fired 10 at a time through swytchcode exec against Stripe test mode, the way a confused agent or a flaky network retries.`;
  $("#retry-grid").innerHTML = `
    <div class="panel badc"><h3>Without an idempotency key</h3><div class="big">${R.without_key.refunds} refunds</div><p class="status">$${(R.without_key.refunded_cents / 100).toFixed(2)} paid out for a $1.00 decision.</p></div>
    <div class="panel good"><h3>With the key Refund Desk derives from the complaint</h3><div class="big">${R.with_key.refunds} refund</div><p class="status">$${(R.with_key.refunded_cents / 100).toFixed(2)} paid out. Every repeat call got the same refund back.</p></div>`;
  $("#retry-note").textContent = R.note;
  $("#policies").innerHTML = N.policies.map((p) => `<li><span><code>${esc(p.id)}</code><br>${esc(p.rule)}</span><span>${esc(p.tested)}</span></li>`).join("");
  $("#n-past").textContent = N.data.past_count.toLocaleString("en-US");
  $("#foot-data").textContent = N.data.credit;
  if (N.repo_url) $("#repo-link").href = N.repo_url; else $("#repo-link").remove();
}

$("#paste-btn").addEventListener("click", () => $("#paste-dialog").showModal());
$("#paste-cancel").addEventListener("click", () => $("#paste-dialog").close());
$("#paste-form").addEventListener("submit", (e) => {
  const text = $("#paste-text").value.trim();
  if (text.length < 40) { e.preventDefault(); return; }
  const c = { id: "pasted", pasted: true, narrative: text, product: $("#paste-product").value.trim(), issue: "" };
  select(c);
  decide(c);
});
boot();
