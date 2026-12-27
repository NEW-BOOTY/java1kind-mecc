// Copyright © 2026 Devin B. Royal. All Rights Reserved.
// Plain-node tests: node tests.mjs
import assert from "node:assert/strict";
import { analyze, normalizePlan, findCycle, topoOrder, criticalPath, hashPassword } from "./worker.js";

let passed = 0;
const t = (name, fn) => { fn(); passed++; console.log("ok -", name); };
const ta = async (name, fn) => { await fn(); passed++; console.log("ok -", name); };

const good = { name: "Release plan", steps: [
  { id: "snapshot", title: "Capture snapshot", dependsOn: [], owner: "rel", estimateMinutes: 15 },
  { id: "checks", title: "Run static checks", dependsOn: ["snapshot"], owner: "rel", estimateMinutes: 10 },
  { id: "gate1", title: "Approve release", dependsOn: ["checks"], owner: "owner", estimateMinutes: 5, gate: true, gateStatus: "approved" },
  { id: "notes", title: "Publish notes", dependsOn: ["gate1"], owner: "rel", estimateMinutes: 10 },
]};

t("valid gated plan: acyclic, ordered, ready, high score, no code executed", () => {
  const r = analyze(good);
  assert.equal(r.output.executedCode, false);
  assert.equal(r.output.ready, true);
  assert.deepEqual(r.output.executionOrder, ["snapshot", "checks", "gate1", "notes"]);
  assert.equal(r.output.criticalPath.minutes, 40);
  assert.ok(r.score >= 90, `score ${r.score}`);
  assert.match(r.summary, /No code was executed/);
});

t("cycle detection reports the cycle and blocks readiness", () => {
  const cyclic = { name: "Cyclic plan", steps: [
    { id: "a", title: "Step A", dependsOn: ["c"], owner: "x", estimateMinutes: 1 },
    { id: "b", title: "Step B", dependsOn: ["a"], owner: "x", estimateMinutes: 1 },
    { id: "c", title: "Step C", dependsOn: ["b"], owner: "x", estimateMinutes: 1 },
  ]};
  assert.ok(findCycle(normalizePlan(cyclic).steps));
  const r = analyze(cyclic);
  assert.equal(r.output.ready, false);
  assert.equal(r.output.executionOrder, null);
  assert.ok(r.output.cycle.length >= 3);
  assert.ok(r.findings.some(f => /cycle/i.test(f.title)));
  assert.ok(r.score <= 60);
});

t("pending and rejected gates block readiness and downstream steps", () => {
  const pending = structuredClone(good); pending.steps[2].gateStatus = "pending";
  const rp = analyze(pending);
  assert.equal(rp.output.ready, false);
  assert.deepEqual(rp.output.gates.pending, ["gate1"]);
  assert.deepEqual(rp.output.blockedSteps, ["notes"]);
  const rejected = structuredClone(good); rejected.steps[2].gateStatus = "rejected";
  const rr = analyze(rejected);
  assert.equal(rr.output.ready, false);
  assert.ok(rr.findings.some(f => f.level === "error" && /rejected/i.test(f.title)));
  assert.ok(rr.score < rp.score);
});

t("risky ungated step is flagged; gating it clears the finding", () => {
  const risky = { name: "Risky plan", steps: [
    { id: "ship", title: "Deploy to production", dependsOn: [], owner: "x", estimateMinutes: 5 },
  ]};
  assert.ok(analyze(risky).findings.some(f => /without an approval gate/i.test(f.title)));
  risky.steps[0].gate = true; risky.steps[0].gateStatus = "approved";
  assert.ok(!analyze(risky).findings.some(f => /without an approval gate/i.test(f.title)));
});

t("missing owner/estimate deduct from readiness but do not throw", () => {
  const sparse = { name: "Sparse plan", steps: [{ id: "only", title: "Only step", dependsOn: [] }] };
  const r = analyze(sparse);
  assert.ok(r.score < 100);
  assert.ok(r.findings.some(f => /without an owner/i.test(f.title)));
});

t("structural errors throw: duplicate id, unknown dependency, self-dependency, empty steps, bad JSON", () => {
  assert.throws(() => analyze({ name: "Dup plan", steps: [
    { id: "a", title: "One step", dependsOn: [] }, { id: "a", title: "Two step", dependsOn: [] } ] }), /Duplicate/);
  assert.throws(() => analyze({ name: "Bad dep", steps: [{ id: "a", title: "One step", dependsOn: ["ghost"] }] }), /unknown step/);
  assert.throws(() => analyze({ name: "Self dep", steps: [{ id: "a", title: "One step", dependsOn: ["a"] }] }), /itself/);
  assert.throws(() => analyze({ name: "Empty plan", steps: [] }), /steps are required/);
  assert.throws(() => analyze({ text: "{not json" }), /Invalid JSON/);
  assert.throws(() => analyze({ name: "x", steps: [{ id: "a", title: "One step" }] }), /name is required/);
});

t("topoOrder and criticalPath handle branching DAGs", () => {
  const plan = normalizePlan({ name: "Branch plan", steps: [
    { id: "a", title: "Start here", dependsOn: [], estimateMinutes: 10 },
    { id: "b", title: "Short branch", dependsOn: ["a"], estimateMinutes: 5 },
    { id: "c", title: "Long branch", dependsOn: ["a"], estimateMinutes: 50 },
    { id: "d", title: "Join branches", dependsOn: ["b", "c"], estimateMinutes: 1 },
  ]});
  const order = topoOrder(plan.steps);
  assert.ok(order.indexOf("a") < order.indexOf("b") && order.indexOf("c") < order.indexOf("d"));
  const cp = criticalPath(plan.steps, order);
  assert.deepEqual(cp.path, ["a", "c", "d"]);
  assert.equal(cp.minutes, 61);
});

t("gateStatus is normalized: ungated steps are not_required, gated default pending", () => {
  const plan = normalizePlan({ name: "Gate defaults", steps: [
    { id: "a", title: "Plain step", dependsOn: [] },
    { id: "b", title: "Gated step", dependsOn: ["a"], gate: true },
  ]});
  assert.equal(plan.steps[0].gateStatus, "not_required");
  assert.equal(plan.steps[1].gateStatus, "pending");
});

await ta("password hashing: salted, deterministic per salt, differs across salts", async () => {
  const a = await hashPassword("correct horse battery");
  const b = await hashPassword("correct horse battery", a.salt);
  const c = await hashPassword("correct horse battery");
  const wrong = await hashPassword("wrong password here", a.salt);
  assert.equal(a.hash, b.hash);
  assert.notEqual(a.salt, c.salt);
  assert.notEqual(a.hash, wrong.hash);
  assert.ok(!a.hash.includes("correct"));
});

console.log(`\n${passed} tests passed.`);
// Copyright © 2026 Devin B. Royal. All Rights Reserved.
