// Copyright © 2026 Devin B. Royal. All Rights Reserved.
// MECC — Muse Engineering Command Center (functional client platform).
// Orchestration plans, approval gates, and SAFE built-in static checks only.
// No client code is ever executed. Discovered-project execution remains BLOCKED:
// MECC Phases 3-4 were proven on synthetic fixtures only (see AUDIT.md).
const CONFIG = {
  slug: "mecc", name: "MECC",
  tagline: "Engineering orchestration with approval gates — plan the work, gate the risk, and run safe static checks before anything executes.",
  status: "Functional client platform. MECC (Muse Engineering Command Center) advanced from read-only engineering intelligence to authorization-controlled build/test orchestration; Phases 3 and 4 were proven on synthetic fixtures only, and no discovered project has been executed or modified.",
  limitations: "This platform runs built-in static checks only (plan validation, dependency cycle detection, readiness scoring). It never executes client code, shell commands, or discovered projects — discovered-project execution is BLOCKED. A passing check is not a build, test, or deployment result.",
  accent: "#d4a72c",
};
const RISKY = /\b(deploy|release|publish|delete|destroy|drop|migrate|production|prod|rm\s+-rf|force[- ]push|rotate|revoke|charge|payment)\b/i;
const ID_RE = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/;

// ---------- Core workflow: deterministic static plan analysis ----------
export function normalizePlan(input) {
  let plan = input?.plan ?? input;
  if (typeof input?.text === "string" && input.text.trim()) {
    try { plan = JSON.parse(input.text); } catch { throw new Error("Invalid JSON: paste a plan object with a steps array."); }
  }
  if (!plan || typeof plan !== "object" || Array.isArray(plan)) throw new Error("A plan object is required.");
  const name = String(plan.name || plan.title || "").trim().slice(0, 160);
  if (name.length < 3) throw new Error("Plan name is required (at least 3 characters).");
  if (!Array.isArray(plan.steps) || plan.steps.length === 0) throw new Error("Plan steps are required: provide a non-empty steps array.");
  if (plan.steps.length > 100) throw new Error("Plan must contain at most 100 steps.");
  const seen = new Set();
  const steps = plan.steps.map((s, i) => {
    if (!s || typeof s !== "object") throw new Error(`Step ${i + 1} is invalid: each step must be an object.`);
    const id = String(s.id || "").trim();
    if (!ID_RE.test(id)) throw new Error(`Step ${i + 1} has an invalid id "${id}": use letters, digits, - or _.`);
    if (seen.has(id)) throw new Error(`Duplicate step id "${id}": step ids must be unique.`);
    seen.add(id);
    const title = String(s.title || "").trim().slice(0, 200);
    if (title.length < 3) throw new Error(`Step "${id}" title is required (at least 3 characters).`);
    const depsRaw = s.dependsOn ?? s.dependencies ?? s.deps ?? [];
    if (!Array.isArray(depsRaw)) throw new Error(`Step "${id}" dependsOn must be an array of step ids.`);
    const dependsOn = [...new Set(depsRaw.map(d => String(d).trim()).filter(Boolean))];
    if (dependsOn.includes(id)) throw new Error(`Step "${id}" must not depend on itself.`);
    const est = s.estimateMinutes == null ? null : Number(s.estimateMinutes);
    if (est != null && (!Number.isFinite(est) || est < 0 || est > 100000)) throw new Error(`Step "${id}" estimateMinutes is invalid.`);
    const gate = s.gate === true || s.requiresApproval === true;
    const prior = ["pending", "approved", "rejected"].includes(s.gateStatus) ? s.gateStatus : null;
    return {
      id, title, dependsOn,
      owner: String(s.owner || "").trim().slice(0, 120),
      estimateMinutes: est,
      gate,
      gateStatus: gate ? (prior || "pending") : "not_required",
      gateNote: String(s.gateNote || "").slice(0, 500),
      gateDecidedAt: s.gateDecidedAt || null,
    };
  });
  for (const s of steps) for (const d of s.dependsOn)
    if (!seen.has(d)) throw new Error(`Step "${s.id}" depends on unknown step "${d}".`);
  return { name, description: String(plan.description || "").slice(0, 1000), steps };
}

export function findCycle(steps) {
  const byId = new Map(steps.map(s => [s.id, s]));
  const state = new Map(); // 0 unvisited handled by absence, 1 in-stack, 2 done
  const stack = [];
  let cycle = null;
  const visit = (id) => {
    if (cycle) return;
    state.set(id, 1); stack.push(id);
    for (const dep of byId.get(id).dependsOn) {
      if (cycle) return;
      if (state.get(dep) === 1) { cycle = [...stack.slice(stack.indexOf(dep)), dep]; return; }
      if (!state.has(dep)) visit(dep);
    }
    stack.pop(); state.set(id, 2);
  };
  for (const s of steps) { if (!state.has(s.id)) visit(s.id); if (cycle) break; }
  return cycle;
}

export function topoOrder(steps) {
  const indeg = new Map(steps.map(s => [s.id, s.dependsOn.length]));
  const dependents = new Map(steps.map(s => [s.id, []]));
  for (const s of steps) for (const d of s.dependsOn) dependents.get(d).push(s.id);
  const queue = steps.filter(s => indeg.get(s.id) === 0).map(s => s.id);
  const order = [];
  while (queue.length) {
    const id = queue.shift(); order.push(id);
    for (const n of dependents.get(id)) { indeg.set(n, indeg.get(n) - 1); if (indeg.get(n) === 0) queue.push(n); }
  }
  return order.length === steps.length ? order : null;
}

export function criticalPath(steps, order) {
  if (!order) return null;
  const byId = new Map(steps.map(s => [s.id, s]));
  const best = new Map(); // id -> {minutes, path}
  for (const id of order) {
    const s = byId.get(id);
    let prev = { minutes: 0, path: [] };
    for (const d of s.dependsOn) if (best.get(d).minutes > prev.minutes) prev = best.get(d);
    best.set(id, { minutes: prev.minutes + (s.estimateMinutes || 0), path: [...prev.path, id] });
  }
  let top = { minutes: 0, path: [] };
  for (const v of best.values()) if (v.minutes > top.minutes) top = v;
  return top;
}

// analyze(): real deterministic static checks. Throws Error on structurally invalid input.
export function analyze(input) {
  const plan = normalizePlan(input);
  const { steps } = plan;
  const findings = [];
  const checks = [];
  const cycle = findCycle(steps);
  const order = cycle ? null : topoOrder(steps);
  let score = 100;

  checks.push({ name: "plan_validation", status: "PASS", detail: `${steps.length} step(s), unique ids, all dependencies resolve.` });
  if (cycle) {
    score -= 40;
    findings.push({ level: "error", title: "Dependency cycle detected", detail: `Cycle: ${cycle.join(" → ")}. No execution order exists until the cycle is broken.` });
    checks.push({ name: "dependency_cycle_detection", status: "FAIL", detail: `Cycle: ${cycle.join(" → ")}` });
  } else {
    checks.push({ name: "dependency_cycle_detection", status: "PASS", detail: `Acyclic. Valid order: ${order.join(" → ")}` });
  }

  const cp = criticalPath(steps, order);
  if (cp) checks.push({ name: "critical_path", status: "PASS", detail: cp.minutes > 0 ? `Longest estimated path ${cp.path.join(" → ")} = ${cp.minutes} minute(s).` : "No estimates supplied, so critical-path duration is 0 minutes (unknown, not instant)." });

  const gates = steps.filter(s => s.gate);
  const pending = gates.filter(s => s.gateStatus === "pending");
  const rejected = gates.filter(s => s.gateStatus === "rejected");
  const approved = gates.filter(s => s.gateStatus === "approved");
  if (rejected.length) { score -= 25; findings.push({ level: "error", title: "Approval gate rejected", detail: `Rejected gate(s): ${rejected.map(s => s.id).join(", ")}. The plan must not proceed past a rejected gate.` }); }
  if (pending.length) { score -= Math.min(20, pending.length * 5); findings.push({ level: "warning", title: "Approval gate(s) pending", detail: `Awaiting decision: ${pending.map(s => s.id).join(", ")}.` }); }
  checks.push({ name: "approval_gates", status: rejected.length ? "FAIL" : pending.length ? "WARNING" : "PASS", detail: `${gates.length} gate(s): ${approved.length} approved, ${pending.length} pending, ${rejected.length} rejected.` });

  const riskyUngated = steps.filter(s => !s.gate && RISKY.test(s.title));
  if (riskyUngated.length) { score -= Math.min(20, riskyUngated.length * 10); findings.push({ level: "warning", title: "Risky step without an approval gate", detail: `Consider gating: ${riskyUngated.map(s => `"${s.id}" (${s.title})`).join(", ")}.` }); }
  checks.push({ name: "risky_step_gating", status: riskyUngated.length ? "WARNING" : "PASS", detail: riskyUngated.length ? `${riskyUngated.length} risky-looking step(s) have no gate.` : "No risky-looking ungated steps found by keyword scan." });

  const noOwner = steps.filter(s => !s.owner);
  if (noOwner.length) { score -= Math.min(15, noOwner.length * 3); findings.push({ level: "warning", title: "Step(s) without an owner", detail: noOwner.map(s => s.id).join(", ") }); }
  const noEst = steps.filter(s => s.estimateMinutes == null);
  if (noEst.length) { score -= Math.min(10, noEst.length * 2); findings.push({ level: "info", title: "Step(s) without an estimate", detail: noEst.map(s => s.id).join(", ") }); }
  const titles = new Map();
  for (const s of steps) titles.set(s.title.toLowerCase(), (titles.get(s.title.toLowerCase()) || 0) + 1);
  const dupTitles = [...titles.entries()].filter(([, n]) => n > 1).map(([t]) => t);
  if (dupTitles.length) { score -= 5; findings.push({ level: "warning", title: "Duplicate step titles", detail: dupTitles.join("; ") }); }
  if (!gates.length && steps.length > 1) { score -= 5; findings.push({ level: "info", title: "No approval gates in plan", detail: "MECC orchestration is authorization-controlled; consider gating at least the riskiest step." }); }

  // Blocked = depends (transitively, one level reported) on a rejected/pending gate step other than itself.
  const gateBlocked = new Set([...pending, ...rejected].map(s => s.id));
  const blockedSteps = steps.filter(s => s.dependsOn.some(d => gateBlocked.has(d))).map(s => s.id);
  checks.push({ name: "readiness_scoring", status: score >= 80 ? "PASS" : score >= 50 ? "WARNING" : "FAIL", detail: `Readiness score computed from cycle/gate/risk/ownership/estimate findings.` });

  score = Math.max(0, Math.min(100, score));
  const ready = !cycle && !rejected.length && !pending.length;
  const summary = `Static checks for "${plan.name}": readiness ${score}/100, ${steps.length} step(s), ${gates.length} gate(s) (${approved.length} approved, ${pending.length} pending, ${rejected.length} rejected)${cycle ? ", dependency cycle found" : ""}. ${ready ? "All gates approved and plan is acyclic." : "Not ready to proceed."} No code was executed.`;
  return {
    summary, score, findings,
    output: {
      kind: "static_check_job", executedCode: false,
      note: "Built-in static checks only. No client code, shell command, or discovered project was executed.",
      planName: plan.name, ready, executionOrder: order, cycle,
      criticalPath: cp, blockedSteps,
      gates: { total: gates.length, approved: approved.map(s => s.id), pending: pending.map(s => s.id), rejected: rejected.map(s => s.id) },
      checks,
    },
  };
}

// ---------- Auth / platform plumbing (template base, kept intact) ----------
const enc = new TextEncoder();
const b64 = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf)));
const unb64 = (s) => Uint8Array.from(atob(s), c => c.charCodeAt(0));
async function sha256(s) { return b64(await crypto.subtle.digest("SHA-256", enc.encode(s))); }
export async function hashPassword(pw, saltB64) {
  const salt = saltB64 ? unb64(saltB64) : crypto.getRandomValues(new Uint8Array(16));
  const key = await crypto.subtle.importKey("raw", enc.encode(pw), "PBKDF2", false, ["deriveBits"]);
  const bits = await crypto.subtle.deriveBits({ name: "PBKDF2", salt, iterations: 100000, hash: "SHA-256" }, key, 256);
  return { salt: b64(salt.buffer), hash: b64(bits) };
}
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const json = (o, status = 200, extra = {}) => new Response(JSON.stringify(o), { status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", ...extra } });
function cookie(req, name) { const m = (req.headers.get("Cookie") || "").match(new RegExp(name + "=([^;]+)")); return m ? decodeURIComponent(m[1]) : null; }
async function audit(db, userId, action, detail) { try { await db.prepare("INSERT INTO mecc_audit_log(user_id,action,detail,created_at) VALUES(?,?,?,?)").bind(userId || null, action, String(detail || "").slice(0, 500), new Date().toISOString()).run(); } catch {} }
async function currentUser(req, db) {
  const tok = cookie(req, "session"); if (!tok) return null;
  const th = await sha256(tok);
  const row = await db.prepare("SELECT u.id,u.email,u.name,s.csrf FROM mecc_sessions s JOIN mecc_users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires_at>?").bind(th, new Date().toISOString()).first();
  return row || null;
}

// Plans and check-jobs live in mecc_records, tenant-isolated by user_id.
// Tables are mecc_-prefixed: the Cloudflare account is at its 10-D1 limit (error 7406),
// so MECC shares an existing JAVA1KIND D1 with fully isolated prefixed tables. See REPORT.md.
function parseRecord(r) {
  let input = null, result = null;
  try { input = JSON.parse(r.input || "null"); } catch {}
  try { result = JSON.parse(r.result || "null"); } catch {}
  return { id: r.id, title: r.title, kind: input?.kind || "record", planId: input?.planId ?? null, input, result, created_at: r.created_at };
}
async function getPlan(db, userId, planId) {
  const r = await db.prepare("SELECT id,title,input,result,created_at FROM mecc_records WHERE id=? AND user_id=?").bind(planId, userId).first();
  if (!r) return null;
  const rec = parseRecord(r);
  return rec.kind === "plan" ? rec : null;
}

function heroSvg() {
  // Original artwork: a gated dependency graph — gold nodes, silver edges, one red gate diamond.
  const nodes = [[90,300],[90,120],[300,210],[500,110],[500,310],[690,210]];
  const edges = [[0,2],[1,2],[2,3],[2,4],[3,5],[4,5]];
  return `<svg viewBox="0 0 800 420" role="img" aria-label="MECC gated orchestration graph artwork"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#09090b"/><stop offset=".55" stop-color="#171410"/><stop offset="1" stop-color="#33270d"/></linearGradient></defs><rect width="800" height="420" fill="url(#g)"/>`
    + edges.map(([a,b]) => `<line x1="${nodes[a][0]}" y1="${nodes[a][1]}" x2="${nodes[b][0]}" y2="${nodes[b][1]}" stroke="#c9c9d1" stroke-width="2.5" opacity=".75"/>`).join("")
    + nodes.map(([x,y],i) => i === 2
        ? `<rect x="${x-30}" y="${y-30}" width="60" height="60" transform="rotate(45 ${x} ${y})" fill="none" stroke="#c0272d" stroke-width="4"/><text x="${x}" y="${y+6}" fill="#ffb3b8" font-family="system-ui" font-size="15" text-anchor="middle">GATE</text>`
        : `<circle cx="${x}" cy="${y}" r="26" fill="#121216" stroke="#d4a72c" stroke-width="3.5"/><circle cx="${x}" cy="${y}" r="6" fill="#d4a72c"/>`).join("")
    + `<text x="48" y="66" fill="#f5e7bd" font-family="Georgia,serif" font-size="46">MECC</text><text x="50" y="98" fill="#c9c9d1" font-family="system-ui" font-size="18">Plan · Gate · Verify — before anything runs</text></svg>`;
}

function page() {
  const example = JSON.stringify({ name: "Release readiness plan", description: "Static-check demo plan", steps: [
    { id: "snapshot", title: "Capture source snapshot", dependsOn: [], owner: "release", estimateMinutes: 15 },
    { id: "checks", title: "Run static plan checks", dependsOn: ["snapshot"], owner: "release", estimateMinutes: 10 },
    { id: "approve-release", title: "Approve production release", dependsOn: ["checks"], owner: "owner", estimateMinutes: 5, gate: true },
    { id: "announce", title: "Announce release notes", dependsOn: ["approve-release"], owner: "release", estimateMinutes: 10 },
  ] }, null, 2);
  return `<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>MECC — JAVA1KIND™</title><style>
*{box-sizing:border-box}body{margin:0;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:#08080a;color:#ececf1}
a{color:#e9c766}header{display:flex;justify-content:space-between;align-items:center;padding:18px 28px;border-bottom:1px solid #2b2718}
.brand{font-weight:800;letter-spacing:.04em}.brand span{color:${CONFIG.accent}}main{max-width:1120px;margin:auto;padding:28px}
.hero{display:grid;grid-template-columns:1.05fr .95fr;gap:28px;align-items:center}.hero svg{width:100%;height:auto;border:1px solid #3a331d;border-radius:18px}
h1{font-family:Georgia,serif;font-size:clamp(34px,5vw,58px);line-height:1.05;margin:.2em 0}.tag{font-size:20px;color:#cfcfd8;line-height:1.5}
.card{background:#121216;border:1px solid #2e2a1c;border-radius:16px;padding:22px;margin:18px 0}.grid{display:grid;grid-template-columns:1fr 1fr;gap:18px}
input,textarea{width:100%;padding:12px;margin:7px 0 13px;background:#0b0b0e;color:#fff;border:1px solid #444;border-radius:9px;font-family:ui-monospace,Menlo,monospace}
button{background:${CONFIG.accent};color:#111;border:0;padding:10px 16px;border-radius:9px;font-weight:750;cursor:pointer;margin:2px}button.secondary{background:#26262e;color:#fff;border:1px solid #555}button.danger{background:#c0272d;color:#fff}
.badge{display:inline-block;border:1px solid #c0272d;color:#ffb3b8;border-radius:999px;padding:4px 10px;font-size:13px}
.pill{display:inline-block;border:1px solid #555;border-radius:999px;padding:2px 9px;font-size:12px;margin-left:6px}.pill.approved{border-color:#3f9e57;color:#9fe8b1}.pill.rejected{border-color:#c0272d;color:#ffb3b8}.pill.pending{border-color:#d4a72c;color:#f5e7bd}
pre{white-space:pre-wrap;background:#0b0b0e;padding:14px;border-radius:10px;overflow:auto}.muted{color:#aaaab5}.err{color:#ff9aa2}.ok{color:#9fe8b1}
.step{border-left:3px solid #3a331d;padding:6px 0 6px 12px;margin:8px 0}footer{padding:28px;text-align:center;color:#999;border-top:1px solid #2b2718}@media(max-width:820px){.hero,.grid{grid-template-columns:1fr}}
</style></head><body>
<header><div class="brand">JAVA1KIND<span>™</span> · MECC</div><nav><a href="#workspace">Workspace</a> · <a href="mailto:Java1kind@programmer.net">Contact</a></nav></header>
<main>
<section class="hero"><div><span class="badge">Functional client platform — static checks only</span><h1>MECC</h1><p class="tag">${esc(CONFIG.tagline)}</p>
<p>${esc(CONFIG.status)}</p><p class="muted"><strong>Limitations:</strong> ${esc(CONFIG.limitations)}</p>
<p><a href="#workspace"><button>Open your workspace</button></a></p></div><div>${heroSvg()}</div></section>
<section id="workspace" class="grid">
<div class="card"><h2>Account</h2><div id="who" class="muted">Not signed in.</div>
<label>Name<input id="name" autocomplete="name"></label><label>Email<input id="email" type="email" autocomplete="email"></label>
<label>Password<input id="password" type="password" autocomplete="current-password"></label>
<button id="register">Create account</button> <button id="login" class="secondary">Sign in</button> <button id="logout" class="secondary">Sign out</button>
<p id="authmsg"></p></div>
<div class="card"><h2>Create orchestration plan</h2>
<p class="muted">Steps carry dependencies; mark a step <code>"gate": true</code> to require an approve/reject decision. Creating a plan executes nothing.</p>
<label>Plan JSON<textarea id="plan" rows="16">${esc(example)}</textarea></label>
<button id="create">Create plan</button><p id="planmsg"></p></div>
</section>
<section class="card"><h2>Your plans, gates &amp; check jobs</h2><button id="refresh" class="secondary">Refresh</button>
<div id="plans" class="muted">Sign in to see your plans.</div>
<h3>Latest static-check result</h3><pre id="result">Run checks on a plan to see validation, cycle detection, gate state, critical path, and readiness score here. No code is executed.</pre></section>
<section class="card"><h2>Audit trail</h2><div id="audit" class="muted">Sign in to see your audit trail.</div></section>
</main><footer>Copyright © 2026 Devin B. Royal. All Rights Reserved.<br>Support: <a href="mailto:Java1kind@programmer.net">Java1kind@programmer.net</a></footer>
<script>
let csrf=null;const $=id=>document.getElementById(id);
const escH=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
async function api(path,opts={}){opts.headers={...(opts.headers||{}),"Content-Type":"application/json"};if(csrf&&opts.method&&opts.method!=="GET")opts.headers["X-CSRF"]=csrf;const r=await fetch(path,opts);const d=await r.json().catch(()=>({}));if(!r.ok)throw new Error(d.error||("HTTP "+r.status));return d}
function msg(id,t,ok){$(id).textContent=t;$(id).className=ok?"ok":"err"}
async function me(){try{const d=await api("/api/me");csrf=d.csrf;$("who").textContent="Signed in as "+d.user.email;await refresh()}catch{csrf=null;$("who").textContent="Not signed in."}}
async function auth(kind){try{const d=await api("/api/"+kind,{method:"POST",body:JSON.stringify({name:$("name").value,email:$("email").value,password:$("password").value})});csrf=d.csrf;msg("authmsg","Signed in as "+d.user.email,true);await me()}catch(e){msg("authmsg",e.message)}}
$("register").onclick=()=>auth("register");$("login").onclick=()=>auth("login");
$("logout").onclick=async()=>{try{await api("/api/logout",{method:"POST",body:"{}"});csrf=null;msg("authmsg","Signed out.",true);await me()}catch(e){msg("authmsg",e.message)}};
$("create").onclick=async()=>{try{const plan=JSON.parse($("plan").value);const d=await api("/api/records",{method:"POST",body:JSON.stringify(plan)});msg("planmsg","Plan created: "+d.plan.result.name,true);await refresh()}catch(e){msg("planmsg",e.message)}};
window.gate=async(planId,stepId,decision)=>{try{await api("/api/plans/"+planId+"/gate",{method:"POST",body:JSON.stringify({stepId,decision})});await refresh()}catch(e){msg("planmsg",e.message)}};
window.runChecks=async(planId)=>{try{const d=await api("/api/run",{method:"POST",body:JSON.stringify({planId})});$("result").textContent=JSON.stringify(d.result,null,2);await refresh()}catch(e){msg("planmsg",e.message)}};
async function refresh(){try{const d=await api("/api/records");const plans=d.records.filter(r=>r.kind==="plan");const jobs=d.records.filter(r=>r.kind==="job");
$("plans").innerHTML=plans.length?plans.map(p=>{const plan=p.result;const pj=jobs.filter(j=>j.planId===p.id);
return "<div class='card'><h3>"+escH(plan.name)+"</h3><p class='muted'>"+escH(plan.description||"")+" · created "+new Date(p.created_at).toLocaleString()+"</p>"
+plan.steps.map(s=>"<div class='step'><strong>"+escH(s.id)+"</strong> — "+escH(s.title)
+(s.dependsOn.length?"<span class='muted'> after "+escH(s.dependsOn.join(", "))+"</span>":"")
+(s.gate?"<span class='pill "+escH(s.gateStatus)+"'>gate: "+escH(s.gateStatus)+"</span> <button onclick=\\"gate("+p.id+",'"+escH(s.id)+"','approved')\\">Approve</button><button class='danger' onclick=\\"gate("+p.id+",'"+escH(s.id)+"','rejected')\\">Reject</button>":"")
+"</div>").join("")
+"<button onclick='runChecks("+p.id+")'>Run static checks</button>"
+(pj.length?"<p class='muted'>Check-job history: "+pj.map(j=>new Date(j.created_at).toLocaleString()+" — "+escH(j.result.summary)).join("<br>")+"</p>":"<p class='muted'>No check jobs yet.</p>")
+"</div>"}).join(""):"No plans yet. Create one above.";
const a=await api("/api/audit");$("audit").innerHTML=a.events.map(e=>"<p>"+new Date(e.created_at).toLocaleString()+" — "+escH(e.action)+" "+escH(e.detail||"")+"</p>").join("")||"No events yet."}catch(e){$("plans").textContent=e.message}}
$("refresh").onclick=refresh;me();
</script></body></html>`;
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url), db = env.DB;
    const sec = { "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin", "X-Frame-Options": "DENY" };
    try {
      if (url.pathname === "/health") { await db.prepare("SELECT 1").first(); return json({ status: "ok", service: CONFIG.slug, platform: CONFIG.name, mode: "static-checks-only", discoveredProjectExecution: "BLOCKED", time: new Date().toISOString() }, 200, sec); }
      if (url.pathname === "/" && req.method === "GET") return new Response(page(), { headers: { "Content-Type": "text/html; charset=utf-8", ...sec } });
      if (!url.pathname.startsWith("/api/")) return json({ error: "Not found" }, 404, sec);
      let body = {}; if (req.method === "POST") { const t = await req.text(); if (t.length > 200000) return json({ error: "Request too large" }, 413, sec); body = t ? JSON.parse(t) : {}; }
      if (url.pathname === "/api/register" || url.pathname === "/api/login") {
        const email = String(body.email || "").trim().toLowerCase(), pw = String(body.password || "");
        if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email) || pw.length < 10) return json({ error: "Use a valid email and a password of at least 10 characters." }, 400, sec);
        let user;
        if (url.pathname.endsWith("register")) {
          const ex = await db.prepare("SELECT id FROM mecc_users WHERE email=?").bind(email).first();
          if (ex) return json({ error: "Account already exists. Sign in instead." }, 409, sec);
          const { salt, hash } = await hashPassword(pw);
          const r = await db.prepare("INSERT INTO mecc_users(email,name,salt,pass_hash,created_at) VALUES(?,?,?,?,?)").bind(email, String(body.name || "").slice(0, 120), salt, hash, new Date().toISOString()).run();
          user = { id: r.meta.last_row_id, email };
          await audit(db, user.id, "register", email);
        } else {
          const row = await db.prepare("SELECT * FROM mecc_users WHERE email=?").bind(email).first();
          const recent = row ? await db.prepare("SELECT COUNT(*) c FROM mecc_audit_log WHERE user_id=? AND action='login_failed' AND created_at>?").bind(row.id, new Date(Date.now() - 900000).toISOString()).first() : null;
          if (recent && recent.c >= 8) return json({ error: "Too many failed sign-ins. Try again in 15 minutes." }, 429, sec);
          const ok = row && (await hashPassword(pw, row.salt)).hash === row.pass_hash;
          if (!ok) { if (row) await audit(db, row.id, "login_failed", email); return json({ error: "Invalid email or password." }, 401, sec); }
          user = { id: row.id, email: row.email };
          await audit(db, user.id, "login", email);
        }
        const token = b64(crypto.getRandomValues(new Uint8Array(32)).buffer).replaceAll("+", "-").replaceAll("/", "_");
        const csrf = b64(crypto.getRandomValues(new Uint8Array(24)).buffer).replaceAll("+", "-").replaceAll("/", "_");
        await db.prepare("INSERT INTO mecc_sessions(user_id,token_hash,csrf,expires_at,created_at) VALUES(?,?,?,?,?)").bind(user.id, await sha256(token), csrf, new Date(Date.now() + 7 * 864e5).toISOString(), new Date().toISOString()).run();
        return json({ user, csrf }, 200, { ...sec, "Set-Cookie": `session=${encodeURIComponent(token)}; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=604800` });
      }
      const user = await currentUser(req, db);
      if (!user) return json({ error: "Sign in required." }, 401, sec);
      if (req.method === "POST" && req.headers.get("X-CSRF") !== user.csrf) return json({ error: "CSRF check failed. Refresh and sign in again." }, 403, sec);
      if (url.pathname === "/api/me") return json({ user: { id: user.id, email: user.email, name: user.name }, csrf: user.csrf }, 200, sec);
      if (url.pathname === "/api/logout") { await db.prepare("DELETE FROM mecc_sessions WHERE token_hash=?").bind(await sha256(cookie(req, "session"))).run(); await audit(db, user.id, "logout", ""); return json({ ok: true }, 200, { ...sec, "Set-Cookie": "session=; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=0" }); }

      // List plans + check jobs (tenant-isolated).
      if ((url.pathname === "/api/records" || url.pathname === "/api/plans") && req.method === "GET") {
        const r = await db.prepare("SELECT id,title,input,result,created_at FROM mecc_records WHERE user_id=? ORDER BY id DESC LIMIT 100").bind(user.id).all();
        return json({ records: r.results.map(parseRecord) }, 200, sec);
      }
      // Create a plan. Structural validation only; a cyclic plan may be saved so checks can report the cycle.
      if ((url.pathname === "/api/records" || url.pathname === "/api/plans") && req.method === "POST") {
        const plan = normalizePlan(body);
        const r = await db.prepare("INSERT INTO mecc_records(user_id,title,input,result,created_at) VALUES(?,?,?,?,?)")
          .bind(user.id, `plan: ${plan.name}`.slice(0, 160), JSON.stringify({ kind: "plan" }), JSON.stringify(plan).slice(0, 100000), new Date().toISOString()).run();
        await audit(db, user.id, "plan_created", plan.name);
        return json({ id: r.meta.last_row_id, plan: { id: r.meta.last_row_id, kind: "plan", result: plan } }, 201, sec);
      }
      // Approval gate decision: POST /api/plans/:id/gate {stepId, decision, note?}
      const gateMatch = url.pathname.match(/^\/api\/plans\/(\d+)\/gate$/);
      if (gateMatch && req.method === "POST") {
        const planId = Number(gateMatch[1]);
        const rec = await getPlan(db, user.id, planId);
        if (!rec) return json({ error: "Plan not found." }, 404, sec);
        const decision = String(body.decision || "");
        if (!["approved", "rejected"].includes(decision)) return json({ error: "Decision is invalid: use \"approved\" or \"rejected\"." }, 400, sec);
        const step = rec.result.steps.find(s => s.id === String(body.stepId || ""));
        if (!step) return json({ error: "Step not found in this plan." }, 404, sec);
        if (!step.gate) return json({ error: `Step "${step.id}" is not an approval gate.` }, 400, sec);
        step.gateStatus = decision;
        step.gateNote = String(body.note || "").slice(0, 500);
        step.gateDecidedAt = new Date().toISOString();
        await db.prepare("UPDATE mecc_records SET result=? WHERE id=? AND user_id=?").bind(JSON.stringify(rec.result).slice(0, 100000), planId, user.id).run();
        await audit(db, user.id, `gate_${decision}`, `${rec.result.name} / ${step.id}`);
        return json({ ok: true, planId, stepId: step.id, gateStatus: decision, plan: rec.result }, 200, sec);
      }
      // Run SAFE built-in static checks as a persisted job. Never executes client code.
      if (url.pathname === "/api/run" && req.method === "POST") {
        let plan, planId = body.planId != null ? Number(body.planId) : null;
        if (planId != null) {
          const rec = await getPlan(db, user.id, planId);
          if (!rec) return json({ error: "Plan not found." }, 404, sec);
          plan = rec.result;
        } else {
          plan = normalizePlan(body); // ad-hoc plan supplied inline
        }
        const result = analyze(plan);
        const title = `job: ${result.summary}`.slice(0, 160);
        const r = await db.prepare("INSERT INTO mecc_records(user_id,title,input,result,created_at) VALUES(?,?,?,?,?)")
          .bind(user.id, title, JSON.stringify({ kind: "job", planId }), JSON.stringify(result).slice(0, 100000), new Date().toISOString()).run();
        await audit(db, user.id, "static_check_job", result.summary);
        return json({ id: r.meta.last_row_id, planId, result }, 200, sec);
      }
      if (url.pathname === "/api/audit") {
        const r = await db.prepare("SELECT action,detail,created_at FROM mecc_audit_log WHERE user_id=? ORDER BY id DESC LIMIT 50").bind(user.id).all();
        return json({ events: r.results }, 200, sec);
      }
      return json({ error: "Not found" }, 404, sec);
    } catch (e) {
      const status = /invalid|required|missing|duplicate|unknown|must|empty|too|not an approval/i.test(e.message) ? 400 : 500;
      return json({ error: status === 400 ? e.message : "Server error. Your saved work was not changed." }, status, sec);
    }
  }
};
// Copyright © 2026 Devin B. Royal. All Rights Reserved.
