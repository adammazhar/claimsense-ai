// The ClaimSense co-pilot page. No build step, no third-party code.
// The seat token lives only in the password field: it is never written to the page, storage or the URL,
// and travels only as the Authorization header to this same origin.
"use strict";

const $ = (id) => document.getElementById(id);
let last = null; // the last recommendation: claim_id and run_id, for an escalation

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else node.setAttribute(key, value);
  }
  for (const child of children) {
    node.append(child instanceof Node ? child : document.createTextNode(String(child ?? "")));
  }
  return node;
}

function headers(correlation) {
  const h = { "Content-Type": "application/json", "Authorization": "Bearer " + $("token").value.trim() };
  if (correlation) h["X-Correlation-Id"] = correlation;
  return h;
}

function correlationId() {
  return "ui-" + crypto.randomUUID().replace(/-/g, "").slice(0, 16);
}

async function call(method, path, body, correlation) {
  const response = await fetch(path, {
    method, headers: headers(correlation), body: body ? JSON.stringify(body) : undefined,
    credentials: "omit", cache: "no-store", referrerPolicy: "no-referrer",
  });
  let data = null;
  try { data = await response.json(); } catch { data = null; }
  return { status: response.status, data };
}

function showRefusal(status, data) {
  const box = $("refusal");
  const error = (data && data.error) || data || {};
  box.replaceChildren(
    el("h2", {}, `Refused: ${status} ${error.code || ""}`),
    el("p", {}, error.message || "The request was refused."),
    error.hint ? el("p", { class: "muted" }, error.hint) : "",
    error.retry_after ? el("p", { class: "muted" }, `Retry after ${Math.round(error.retry_after)} s.`) : "",
    error.correlation_id ? el("p", { class: "muted small" }, "Correlation ID ", el("code", {}, error.correlation_id)) : "",
  );
  box.hidden = false;
}

function factRow(name, value) {
  const shown = value === null || value === undefined ? "—" : typeof value === "boolean" ? (value ? "yes" : "no") : value;
  return el("tr", {}, el("th", {}, name), el("td", {}, shown));
}

function renderFacts(r) {
  const f = r.deterministic;
  $("facts").replaceChildren(
    factRow("Policy in force at the loss", f.in_term),
    factRow("Coverage on the policy", f.coverage_present),
    factRow("Total-loss ratio", f.total_loss_ratio),
    factRow("Total-loss candidate", f.total_loss_candidate),
    factRow("Days since inception", f.days_since_inception),
    factRow("Photos before inception", f.photos_before_inception),
    factRow("Photos before the loss", f.photos_before_loss),
    factRow("Payable", f.payable),
  );
  const overrides = r.code_overrides || [];
  $("overrides").replaceChildren(...(overrides.length ? [
    el("h3", {}, "Where code changed the model's draft"),
    el("ul", {}, ...overrides.map((o) => el("li", {}, `${o.from_outcome} → ${o.to_outcome}: ${o.rule}`))),
  ] : []));
}

function renderJudgment(r) {
  const box = $("judgment");
  const j = r.judgment;
  if (!j) {
    box.replaceChildren(
      el("p", {}, "No model verdict. The deterministic fallback answered instead."),
      el("p", { class: "muted" }, `Reason: ${r.fallback_reason || "—"} at ${r.fallback_stage || "—"}.`),
    );
    return;
  }
  box.replaceChildren(
    el("table", {},
      factRow("Model's drafted outcome", j.model_outcome),
      factRow("Coverage reading", j.coverage_reading),
      factRow("Fraud indicated", j.fraud_indicated),
      factRow("Injury exposure", j.injury_exposure),
      factRow("Missing documents", (j.missing_documents || []).join(", ") || "none"),
      factRow("Models", (j.model_ids || []).join(", ")),
    ),
    el("h3", {}, "Coverage reasoning"),
    el("p", {}, j.coverage_reasoning),
    el("h3", {}, "Findings"),
    el("ul", {}, ...(j.findings || []).map((f) => el("li", {}, f.statement, " ",
      el("span", { class: "muted small" }, [...f.evidence_clause_ids, ...f.evidence_doc_ids].join(", "))))),
  );
}

async function renderClauses(r, correlation) {
  const box = $("clauses");
  const cited = r.cited_clauses || [];
  if (!cited.length) {
    box.replaceChildren(el("p", { class: "muted" }, "No clause cited. An uncited verdict cannot be APPROVE or DENY."));
    return;
  }
  box.replaceChildren(...cited.map((c) => el("div", { class: "clause", id: "clause-" + c.clause_id },
    el("h3", {}, `${c.clause_id} · ${c.heading}`), el("p", { class: "muted" }, "Loading the wording…"))));
  for (const c of cited) {
    const { status, data } = await call("GET", `/v1/claims/${encodeURIComponent(r.claim_id)}/clauses/${encodeURIComponent(c.clause_id)}`,
      null, correlation);
    const node = $("clause-" + c.clause_id);
    node.lastChild.replaceWith(status === 200
      ? el("blockquote", {}, data.text)
      : el("p", { class: "muted" }, `Wording not available (${status}).`));
  }
}

function render(r) {
  $("refusal").hidden = true;
  $("outcome").textContent = r.outcome;
  $("outcome").className = "outcome " + r.outcome.toLowerCase();
  const fallback = r.verdict_source !== "model";
  $("source").textContent = fallback ? "deterministic fallback" : "model verdict";
  $("source").className = "pill " + (fallback ? "warn" : "model");
  $("confidence").textContent = "confidence: " + r.confidence;
  $("status").textContent = r.status;
  $("result-brain").textContent = "brain: " + (r.brain || "?");
  $("result-brain").className = "pill " + (r.brain === "mock" ? "warn" : "");
  $("reasoning").textContent = r.reasoning;
  $("correlation").textContent = r.correlation_id || "";
  renderFacts(r);
  renderJudgment(r);
  const flags = r.injection_flags || [];
  $("flags-card").hidden = !flags.length;
  $("flags").replaceChildren(...flags.map((f) => el("li", {}, el("code", {}, f.source), " ", f.quote)));
  $("escalated").textContent = "";
  $("result").hidden = false;
}

async function ask(event) {
  event.preventDefault();
  const claim = $("claim").value.trim().toUpperCase();
  const note = $("note").value.trim();
  const correlation = correlationId();
  $("go").disabled = true;
  $("busy").hidden = false;
  $("result").hidden = true;
  $("refusal").hidden = true;
  try {
    const { status, data } = await call("POST", `/v1/claims/${encodeURIComponent(claim)}/recommendation`,
      note ? { note } : {}, correlation);
    if (status !== 200) { showRefusal(status, data); return; }
    last = { claim_id: data.claim_id, run_id: data.run_id };
    render(data);
    await renderClauses(data, correlation);
  } catch (err) {
    showRefusal("network", { message: "The co-pilot could not be reached." });
  } finally {
    $("go").disabled = false;
    $("busy").hidden = true;
  }
}

async function escalate(event) {
  event.preventDefault();
  if (!last) return;
  const body = { target: $("target").value, reason: $("reason").value.trim(), run_id: last.run_id };
  const { status, data } = await call("POST", `/v1/claims/${encodeURIComponent(last.claim_id)}/escalation`, body,
    correlationId());
  if (status === 201 || status === 200) {
    const e = data.escalation;
    $("escalated").textContent = `${status === 200 ? "Already escalated" : "Escalated"} to ${e.target} by ${e.requested_by}.`;
  } else {
    showRefusal(status, data);
  }
}

async function brain() {
  try {
    const response = await fetch("/health", { cache: "no-store" });
    const data = await response.json();
    $("brain").textContent = "brain: " + data.brain;
    $("brain").className = "pill " + (data.brain === "mock" ? "warn" : "model");
  } catch {
    $("brain").textContent = "brain: unreachable";
  }
}

document.addEventListener("DOMContentLoaded", () => {
  $("ask").addEventListener("submit", ask);
  $("escalate").addEventListener("submit", escalate);
  brain();
});
