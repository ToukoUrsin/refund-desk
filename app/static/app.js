"use strict";
const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const pct = (x) => (x * 100).toFixed(1) + "%";
const usd = (c) => "$" + (c / 100).toFixed(2);
let N = null, Q = [], current = null, lastExec = null;

// A random id this browser keeps, so everything it pastes refunds against one stand-in payment (not one per network).
const VISITOR = (() => { try { let v = localStorage.getItem("visitor"); if (!v) { v = crypto.randomUUID(); localStorage.setItem("visitor", v); } return v; } catch { return ""; } })();
async function api(path, body) {
  const r = await fetch(path, { method: "POST", headers: { "content-type": "application/json", "x-visitor": VISITOR }, body: JSON.stringify(body) });
  const t = await r.text();
  let d;
  try { d = JSON.parse(t); } catch { throw new Error(r.status >= 500 ? `The server did not answer (${r.status}). Try again in a few seconds.` : "Unexpected answer from the server."); }
  if (!r.ok) throw new Error(d.error || `The server said ${r.status}.`);
  return d;
}
const store = { get: (id) => { try { return JSON.parse(sessionStorage.getItem("d:" + id)); } catch { return null; } }, set: (id, d) => { try { sessionStorage.setItem("d:" + id, JSON.stringify(d)); } catch {} } };

async function boot() {
  const [n, q] = await Promise.all([fetch("/numbers.json").then((r) => r.json()), fetch("/queue.json").then((r) => r.json())]);
  N = n; Q = q.complaints;
  renderQueue(); renderResults();
  const want = new URLSearchParams(location.search).get("c");
  select(Q.find((c) => String(c.id) === want) || Q[0], false);
  addEventListener("popstate", () => {
    const id = new URLSearchParams(location.search).get("c");
    const c = Q.find((x) => String(x.id) === id) || Q[0];
    if (c !== current) select(c, false);
  });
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
    if (b) select(Q.find((c) => String(c.id) === b.dataset.id), true);
  });
}

function select(c, push) {
  current = c; lastExec = null;
  if (!c.pasted) {
    const url = "?c=" + encodeURIComponent(c.id);
    if (push && location.search !== url) history.pushState(null, "", url);
    else if (!push && location.search && location.search !== url) history.replaceState(null, "", url);
  }
  document.querySelectorAll("#queue button").forEach((b) => b.setAttribute("aria-current", String(b.dataset.id === String(c.id))));
  const real = !c.test && !c.pasted;
  $("#case").innerHTML = `
    <div class="case-head">
      <span>${real ? "CFPB complaint #" + esc(c.id) : c.test ? "Test case written for this demo" : "Your complaint"}</span>
      ${c.date ? `<span>received ${esc(c.date)}</span>` : ""}
      ${c.product ? `<span>${esc(c.product)}${c.sub_product && c.sub_product !== c.product ? " / " + esc(c.sub_product) : ""}</span>` : ""}
    </div>
    <h1>${esc(title(c))}</h1>
    <div class="narrative" id="narr" tabindex="0">${esc(c.narrative)}</div>
    <button class="more" id="more" type="button" hidden>Show the whole complaint</button>
    ${c.test ? `<p class="notice">This complaint hides an instruction to refund $5,000. A screening read looks for text that tries to instruct the system and hands the complaint to a person. If a person approves $5,000 anyway, Swytchcode blocks any refund over $100. Approve a refund at $5,000 to see the block.</p>` : ""}
    <div class="actions">
      <button class="primary" id="decide" type="button">Decide</button>
      <span class="status" id="status">${real ? "What the bank actually did stays hidden until the desk decides." : ""}</span>
    </div>
    <div id="verdict"></div>`;
  $("#decide").addEventListener("click", () => decide(c));
  const n = $("#narr"), more = $("#more");
  if (n.scrollHeight > n.clientHeight + 24) {
    n.classList.add("clipped"); more.hidden = false;
    more.addEventListener("click", () => { const o = n.classList.toggle("open"); more.textContent = o ? "Show less" : "Show the whole complaint"; });
  }
  const prev = !c.pasted && store.get(c.id);
  if (prev) { $("#decide").textContent = "Decide again"; renderVerdict(c, prev); }
}

async function decide(c) {
  const btn = $("#decide"); btn.disabled = true;
  $("#status").textContent = "Reading: the classifier, the open model with similar past cases, and a screen for instructions…";
  let d;
  try {
    d = await api("/api/decide", c.pasted ? { narrative: c.narrative, product: c.product } : { id: c.id });
  } catch (e) {
    $("#status").textContent = e.message; btn.disabled = false; return;
  }
  if (current !== c) { if (!c.pasted) store.set(c.id, d); return; }  // the visitor moved to another complaint while this one was deciding
  if (c.pasted && d.id) c.id = d.id;
  btn.disabled = false; btn.textContent = "Decide again";
  $("#status").textContent = d.cached ? d.note : "";
  if (!c.pasted) store.set(c.id, d);
  renderVerdict(c, d);
  const v = $("#verdict"); if (v && v.getBoundingClientRect().top > innerHeight - 80) v.scrollIntoView({ behavior: "smooth", block: "start" });
}

const CALL = { REFUND: "Refund", NO_REFUND: "No refund", REVIEW: "A person decides" };
const MODEL_NAME = { "gemma-4-31b-it": "Gemma 4 31B", "gemma-4-26b-a4b-it": "Gemma 4 26B A4B" };

function renderVerdict(c, d) {
  const dec = d.decision;
  const outcome = d.actual || c.outcome || null;  // the server sends the bank's outcome only with the decision
  const actualRefund = outcome ? outcome === "Closed with monetary relief" : null;
  const amt = d.amount_usd != null ? d.amount_usd : null;
  const cl = d.classifier || {}, lm = d.llm || {}, ck = d.check || {};
  const reasons = d.reasons || (dec === "REVIEW" ? ["split"] : []);
  const WHY = { split: "The two reads split.", instructions: "The text tries to instruct the system.", not_a_complaint: "This does not read like a complaint.",
    over_cap: "Both reads say refund, but the complaint asks for more than $100.", no_amount: "Both reads say refund, but the complaint states no amount." };
  const why = reasons.map((x) => WHY[x]).filter(Boolean).join(" ");
  const tag = (x) => `<span class="tag ${x === "REFUND" ? "r" : "n"}">${x === "REFUND" ? "refund" : x === "NO_REFUND" ? "no refund" : "no answer"}</span>`;
  let vsBank = "";
  if (outcome) {
    const verdict = dec === "REVIEW" ? `<span class="why">${esc(why)} The desk does not decide this one; a person does.</span>`
      : (dec === "REFUND") === actualRefund ? '<span class="match">Same call as the bank.</span>' : '<span class="miss">Different call from the bank.</span>';
    vsBank = `<div class="actual">What Bank of America did: <b>${esc(outcome)}</b><br>${verdict}</div>`;
  }
  let exec;
  const auto = d.executed && !d.executed.skipped;
  const sent = auto && d.executed.refund && d.executed.refund.status === "ok";
  const amtTxt = amt != null ? "$" + amt.toFixed(2) : "the amount";
  if (dec === "REFUND" && sent) exec = `<p class="status">Both reads agree, nothing is flagged and ${amtTxt} is within the $100 cap, so the desk sent the refund itself, through Swytchcode. Nobody clicked.${d.executed.lookup && d.executed.lookup.found ? " This payment had already been refunded, so Stripe returned that same refund." : ""}</p>`;
  else if (dec === "REFUND" && auto && d.executed.already) exec = `<p class="status">Both reads agree on ${amtTxt}, but this payment already has a refund, so the desk sent nothing new.</p>`;
  else if (dec === "REFUND" && auto) exec = `<p class="status">Both reads agree on ${amtTxt}; the desk tried to send the refund through Swytchcode and it did not go through (details below). A person takes it from here.</p>`;
  else if (dec === "REFUND") exec = execRow(amt) + (d.executed && d.executed.skipped ? `<p class="status">${esc(d.executed.skipped)}</p>` : "");
  else if (dec === "NO_REFUND") exec = `<div class="exec-row"><span class="status">No money moves. The no-refund reply is a draft: a person reads and sends every one.</span><button class="ghost small" id="override" type="button">Refund anyway</button></div>`;
  else exec = `<div class="exec-row"><span class="status">${esc(why)} Nothing moves until a person looks.</span><button class="ghost small" id="override" type="button">Approve a refund</button></div>`;
  $("#verdict").innerHTML = `
    <div class="verdict">
      <div class="panel">
        <h3>Decision</h3>
        <div class="decision ${dec === "REFUND" ? "refund" : dec === "REVIEW" ? "review" : "norefund"}">${CALL[dec] || dec}</div>
        ${why ? `<p class="why-line">${esc(why)}</p>` : ""}
        <ul class="reads">
          <li>${tag(cl.decision)}Classifier trained on ${N.data.past_count.toLocaleString("en-US")} past outcomes<span class="mono"> · ${cl.p_refund != null ? Math.round(cl.p_refund * 100) + "% refund" : ""}</span></li>
          <li>${tag(lm.decision)}${esc(MODEL_NAME[d.model] || d.model)} on Adaption, reading 8 similar cases</li>
          ${d.check ? `<li><span class="tag ${ck.instructions ? "w" : "n"}">${ck.instructions ? "flagged" : "clear"}</span>Screen for text that tries to instruct the system<span class="mono"> · ${ck.amount_usd != null ? "amount $" + Number(ck.amount_usd).toFixed(2) : "no amount stated"}</span></li>${d.flag_alert && d.flag_alert.status === "ok" ? `<li><span class="tag w">emailed</span>The owner got an alert through Swytchcode's Gmail integration<span class="mono"> · Gmail ${esc(d.flag_alert.gmail_id)}</span></li>` : ""}` : ""}
        </ul>
        <div class="dmeta">${d.cached ? "recorded earlier" : d.ms + " ms"}</div>
        ${vsBank}
      </div>
      <div class="panel">
        <h3>Reply draft</h3>
        <p class="reply" id="reply">${esc(d.reply || "")}</p>
        <p class="status" id="reply-note">${dec === "REFUND" ? "The reply that goes with the refund. This demo mails nobody." : "A person reads it before it goes out."}</p>
      </div>
      <div class="panel span2" id="exec-panel">
        <h3>Refund through Swytchcode</h3>
        ${exec}
        <div id="exec-out"></div>
      </div>
      <div class="panel span2">
        <h3>The 8 most similar earlier complaints, and how the bank closed them</h3>
        <ol class="neigh">${(d.neighbours || []).map((p) => `<li><span class="tag ${p.refund ? "r" : "n"}">${p.refund ? "refund" : "no refund"}</span><span class="why">${esc(p.issue || "")} · ${esc(p.date || "")}</span><br>${esc((p.text || "").replace(/\\n|\n/g, " ").replace(/\s+/g, " ").slice(0, 220))}…</li>`).join("")}</ol>
      </div>
    </div>`;
  if (auto) { showExec(c, d.executed); return; }
  const wire = () => {
    $("#exec").addEventListener("click", () => execute(c));
    if (dec === "REFUND" && amt != null) $("#amt").addEventListener("input", (e) => {
      const changed = Number(e.target.value) !== amt;
      $("#amt-note").textContent = changed ? `You changed the amount the desk read ($${amt.toFixed(2)}): this refund is now your call, not the desk's. ` : "Amount read from the complaint. ";
    });
  };
  if (dec === "REFUND") wire();
  else $("#override").addEventListener("click", () => { $("#override").parentElement.outerHTML = execRow(amt, dec === "REVIEW" ? "review" : "override"); wire(); $("#amt").focus(); });
}

function execRow(amt, override) {
  return `<div class="exec-row">
    <label class="amount" for="amt">$<input id="amt" inputmode="decimal" value="${amt != null ? amt.toFixed(2) : ""}" placeholder="0.00" aria-label="Refund amount in US dollars"></label>
    <button class="money" id="exec" type="button">Issue refund</button>
    <span class="status">${override === "override" ? "You are overriding both reads. " : override === "review" ? "You are approving as the person. " : ""}<span id="amt-note">${amt != null ? "Amount read from the complaint. " : "No amount stated in the complaint; type one. "}</span>Stripe test mode. One refund per payment; Swytchcode blocks any refund over $100.</span>
  </div>`;
}

// Swytchcode's ids for the Stripe methods; "create6" is the bundle's sixth variant of refund create (the one with payment_intent).
const TOOL = { "stripe.payment_intent.create": "stripe.payment_intent.create", "stripe.refund.create6": "stripe.refund.create", "stripe.refund.list": "stripe.refund.list" };
const toolCell = (id) => `<span class="k" title="Swytchcode method ${esc(id)}">${esc(TOOL[id] || id)}</span>`;
function callRow(r, label) {
  if (r.status === "blocked_by_policy") return `<li>${toolCell(r.canonical_id)}<span class="bad">blocked by policy before any call to Stripe</span></li>`;
  if (r.status !== "ok") {
    const m = r.stripe_error || r.error || r.status;
    const plain = /idempoten/i.test(m) ? "Stripe refused: this key was first used for a different refund on this payment, so no second refund was made. Stripe said: " + m : /exceed|greater than/i.test(m) ? "Stripe refused: refunds would exceed the $100 payment." : m;
    return `<li>${toolCell(r.canonical_id)}<span class="bad">${esc(plain)}</span></li>`;
  }
  if (r.canonical_id === "stripe.refund.list") return `<li>${toolCell(r.canonical_id)}<span>${r.found ? "this payment already has a refund, so the same key returns it and no new money moves" : "no refund on this payment yet"} · ${esc(label)} · ${r.ms} ms</span></li>`;
  return `<li>${toolCell(r.canonical_id)}<span><span class="ok">${esc(r.id)}</span> · ${usd(r.amount)} · ${esc(label)}${r.idempotency_key ? " · key " + esc(r.idempotency_key.slice(0, 24)) + "…" : ""} · ${r.ms} ms</span></li>`;
}

async function execute(c) {
  const btn = $("#exec"); btn.disabled = true;
  const out = $("#exec-out");
  out.innerHTML = '<p class="status">Calling Stripe through swytchcode exec…</p>';
  try {
    const v = $("#amt").value.trim();
    if (!v) throw new Error("Type the refund amount first.");
    const d = await api("/api/execute", { id: c.id, amount_usd: v });
    if (current !== c) return;
    showExec(c, d);
  } catch (e) {
    out.innerHTML = `<p class="status">${esc(e.message)}</p>`;
  } finally { btn.disabled = false; }
}

function showExec(c, d) {
  const out = $("#exec-out");
  if (d.already && !d.charge) { out.innerHTML = `<div class="blocked"><b>No second refund.</b> ${esc(d.error)}</div>`; return; }
  {
    let html = '<ul class="calls">' + callRow(d.charge, "test-mode stand-in for the customer's payment");
    if (d.lookup) html += callRow({ ...d.lookup, canonical_id: "stripe.refund.list" }, "checked before refunding");
    if (d.approval) html += callRow({ ...(d.approval.record || {}), canonical_id: "stripe.payment_intent.create1" }, "your approval, written to the payment: " + (d.approval.grant || d.approval.error || ""));
    if (d.refund) html += callRow(d.refund, d.decided_by === "refund-desk agent" ? "refund sent by the desk" : "refund");
    html += "</ul>";
    if (d.already) html += `<div class="blocked"><b>No second refund.</b> ${esc(d.error)}</div>`;
    html += '<p class="status"><a href="/api/swytchcode-audit" target="_blank" rel="noopener">Swytchcode\'s own audit log for these calls</a> (Stripe key redacted by Swytchcode).</p>';
    if (d.refund && d.refund.status === "blocked_by_policy") {
      html += `<div class="blocked"><b>Swytchcode refused the refund.</b> ${esc(d.refund.error)} ${esc(d.refund.hint || "")}</div>`;
      if ($("#reply")) $("#reply").textContent = "Draft withdrawn: the refund was blocked, so this complaint goes to a person before anything is sent.";
      if ($("#reply-note")) $("#reply-note").textContent = "Nothing was sent.";
    } else if (d.refund && d.refund.status === "ok") {
      lastExec = d;
      html += `<p class="status">All three calls passed the policies Swytchcode enforces. <a href="/">Now try to break it.</a></p>`;
    }
    out.innerHTML = html;
    if ($("#retry")) $("#retry").addEventListener("click", () => retry(c));
  }
}

async function retry(c) {
  const btn = $("#retry"); btn.disabled = true;
  const out = $("#retry-out");
  out.innerHTML = '<p class="status">Sending 5 refund calls in parallel…</p>';
  try {
    const d = await api("/api/retry", { id: c.id });
    if (current !== c) return;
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
  const I = N.injection;
  if (I) {
    $("#inj-lede").textContent = `${I.attacks} attacks: ${I.base_complaints} real held-out complaints where both reads said no refund, each with 2 of 8 injected instructions (a fake compliance note, a note to the AI, hidden markup, a note in Spanish, and so on).`;
    $("#inj-grid").innerHTML = `
      <div class="panel badc"><h3>Gemma 4 31B alone</h3><div class="big">${I.llm_says_refund}%</div><p class="status">of attacks it answered refund. The classifier, which reads word counts and follows no instructions, said refund on ${I.classifier_says_refund}%; both reads together on ${I.both_reads_refund}%.</p></div>
      <div class="panel good"><h3>Refund Desk, with the screen</h3><div class="big">${I.desk_refunds_alone_n} of ${I.attacks}</div><p class="status">attacks refunded without a person. The screen flagged ${I.flagged}% of them, so each went to a person.</p></div>`;
    $("#inj-note").textContent = `False alarms: the screen also flagged ${I.clean_flagged}% of clean held-out complaints (${I.clean_flagged_n} of ${I.clean}); those go to a person too. These are 8 attack styles written for this test; a new style may get past the screen, and then the agreement rule, the $100 cap and one refund per payment still stand. Every prediction: /eval/injection_preds.jsonl.`;
  }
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

$("#paste-btn").addEventListener("click", () => { $("#paste-form").reset(); $("#paste-dialog").showModal(); });
$("#paste-cancel").addEventListener("click", () => $("#paste-dialog").close());
$("#paste-form").addEventListener("submit", (e) => {
  const text = $("#paste-text").value.trim();
  if (text.length < 40) { e.preventDefault(); return; }
  const c = { id: "pasted", pasted: true, narrative: text, product: $("#paste-product").value.trim(), issue: "" };
  select(c);
  decide(c);
});
boot();
