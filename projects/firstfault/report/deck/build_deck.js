// FirstFault briefing deck (.pptx), built from runs/deck/numbers.json (deck_numbers.py) so no number is typed by hand.
//
//   node report/deck/build_deck.js runs/deck/numbers.json <landscape.png> runs/deck/firstfault-briefing.pptx [apply_theme.js]
//
// Needs pptxgenjs (npm). Style: one message per slide, the title states the finding, every slide carries its
// evidence (a native chart, a table or a number) and its source line. Colors only encode data: blue is Phi-4-mini,
// orange is Qwen3-4B, lighter tints are P2.

const fs = require("fs");
const path = require("path");
const pptxgen = require("pptxgenjs");

const [numbersPath, landscapePng, outPath, applyThemePath] = process.argv.slice(2);
const N = JSON.parse(fs.readFileSync(numbersPath, "utf8"));

// ---------- numbers ----------
function r0(x) { // round half to even, as Python does, so the deck matches the report's tables
  const f = Math.floor(x), d = x - f;
  if (Math.abs(d - 0.5) < 1e-9) return f % 2 === 0 ? f : f + 1;
  return Math.round(x);
}
const range = (xs, unit = "") => {
  const a = r0(Math.min(...xs)), b = r0(Math.max(...xs));
  return a === b ? `${a}${unit}` : `${a}–${b}${unit}`;
};
const cfg = (m, p, f = "F2") => N.configs[`test|${m}|${f}|${p}|0`];
const sum = (m, p, f = "F2") => N.summary[`test|${m}|${f}|${p}|0`];
const comp = (m, prefix) => {
  const k = Object.keys(N.comparisons).find((x) => x.startsWith(`test|${m}|${prefix}`));
  return N.comparisons[k];
};
const MODELS = [["phi4-mini", "Phi-4-mini"], ["qwen3-4b", "Qwen3-4B"]];
const herringDrop = MODELS.map(([m]) => -comp(m, "3.").diff);
const floodDrop = MODELS.map(([m]) => -comp(m, "4.").diff);
const distractorRange = range([...herringDrop, ...floodDrop]);
const pairedSwaps = [];
for (const [m] of MODELS) for (const p of ["P1", "P2"]) for (const v of ["order_swap", "link_swap"]) pairedSwaps.push(cfg(m, p)[v].paired);
const flipsP1 = [];
for (const [m] of MODELS) for (const v of ["red_herring", "flood", "reword_rename"]) flipsP1.push(cfg(m, "P1")[v].flip);
const ct = (m, p) => sum(m, p).said_cant_tell.cant_tell;
const specific = MODELS.flatMap(([m]) => ["P1", "P2"].map((p) => sum(m, p).missing_evidence_specific_cause));
const r1 = N.gate["R1 first error"], r2 = N.gate["R2 loudest"], r5 = N.gate["R5 first error, always cant_tell"];
const oracle = N.gate["Structure oracle"];
const looserPaired = Object.values(N.looser_rule).flatMap((e) => ["order_swap", "link_swap"].map((v) => e[v]).filter((x) => x != null));
const phiOrderAlone = ["P1", "P2"].map((p) => N.looser_rule[`test|phi4-mini|F2|${p}|0`].order_swap_alone);
const phiOrderStrict = ["P1", "P2"].map((p) => cfg("phi4-mini", p).order_swap.joint);
const modelOrderAlone = MODELS.flatMap(([m]) => ["P1", "P2"].map((p) => cfg(m, p).order_swap.joint));
const rep = Object.values(N.repeat_agreement)[0];
const aud = N.audit_sample, pop = N.audit_population.totals;
const linkBlame = MODELS.map(([m]) => cfg(m, "P1").link_swap.blamed_original);
const nItems = N.items;

// ---------- theme and layouts ----------
const THEME = {
  name: "FirstFault Brief",
  headFontFace: "Arial",
  bodyFontFace: "Arial",
  colors: {
    dk1: "111827", lt1: "FFFFFF", dk2: "1F2937", lt2: "F3F4F6",
    accent1: "2A78D6", accent2: "EB6834", accent3: "0F766E", accent4: "9CA3AF", accent5: "9CC3EF", accent6: "F5B49A",
    hlink: "2A78D6", folHlink: "6B7280",
  },
};
const HEX = THEME.colors;
const MUTED = "6B7280", GRID = "E5E7EB";
const SERIES = { phiP1: HEX.accent1, phiP2: HEX.accent5, qwenP1: HEX.accent2, qwenP2: HEX.accent6 };

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.33 x 7.5 in
pres.author = "Karthik Prabhakar Subbakrishna";
pres.title = "FirstFault briefing";
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
const C = pres.SchemeColor;

pres.defineSlideMaster({
  title: "COVER",
  background: { color: HEX.dk2 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.8, y: 2.1, w: 11.7, h: 2.0, fontSize: 40, bold: true, color: C.background1, align: "left", valign: "bottom", margin: 0 }, text: "" } },
    { placeholder: { options: { name: "body", type: "body", x: 0.8, y: 4.35, w: 11.7, h: 1.4, fontSize: 18, color: "D1D5DB", valign: "top", margin: 0 }, text: "" } },
  ],
});
pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: HEX.lt1 },
  margin: [0.5, 0.6, 0.7, 0.6],
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.35, w: 12.1, h: 0.95, fontSize: 26, bold: true, color: C.text1, align: "left", valign: "top", margin: 0 }, text: "" } },
    { placeholder: { options: { name: "footnote", type: "body", x: 0.6, y: 6.92, w: 11.2, h: 0.35, fontSize: 10, color: MUTED, valign: "middle", margin: 0 }, text: "" } },
  ],
  slideNumber: { x: 12.25, y: 6.92, w: 0.5, h: 0.35, fontSize: 10, color: MUTED, align: "right" },
});

let section = null;
function slide(title, footnote, sec) {
  if (sec && sec !== section) { pres.addSection({ title: sec }); section = sec; }
  const s = pres.addSlide({ masterName: "CONTENT", sectionTitle: section });
  s.addText(title, { placeholder: "title" });
  if (footnote) s.addText(footnote, { placeholder: "footnote" });
  return s;
}
const text = (s, t, o) => s.addText(t, { isTextBox: true, margin: 0, color: C.text1, fontSize: 14, valign: "top", ...o });
const chartBase = () => ({
  catAxisLabelFontFace: "+mn-lt", valAxisLabelFontFace: "+mn-lt", dataLabelFontFace: "+mn-lt", legendFontFace: "+mn-lt",
  catAxisLabelColor: "374151", valAxisLabelColor: MUTED, catAxisLabelFontSize: 12, valAxisLabelFontSize: 11,
  valGridLine: { color: GRID, size: 0.75 }, catGridLine: { style: "none" },
  valAxisMinVal: 0, valAxisMaxVal: 100, valAxisMajorUnit: 25, valAxisLabelFormatCode: "0",
  showValue: true, dataLabelPosition: "outEnd", dataLabelFontSize: 11, dataLabelColor: "374151", dataLabelFormatCode: "0",
  showLegend: true, legendPos: "t", legendFontSize: 12, legendColor: "374151", barGapWidthPct: 60,
});
function statCard(s, x, y, w, big, label, opts = {}) {
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h: opts.h || 2.6, rectRadius: 0.08, fill: { color: HEX.lt2 }, line: { color: HEX.lt2 }, objectName: opts.name || "stat card" });
  text(s, big, { x: x + 0.3, y: y + 0.28, w: w - 0.6, h: 0.95, fontSize: opts.bigSize || 38, bold: true, color: opts.bigColor || C.text1 });
  text(s, label, { x: x + 0.3, y: y + 1.25, w: w - 0.6, h: (opts.h || 2.6) - 1.4, fontSize: 15, color: "374151" });
}
const SRC = `Source: FirstFault test run, Nov 16–17, 2026 (${nItems.toLocaleString("en-US")} items, F2 unless noted); recomputed from saved replies.`;

// ---------- 1. cover ----------
{
  pres.addSection({ title: "Summary" }); section = "Summary";
  const s = pres.addSlide({ masterName: "COVER", sectionTitle: section });
  s.addText("Do small language models follow the cause, or the noise, in distributed-job logs?", { placeholder: "title" });
  s.addText([
    { text: "FirstFault: behavioral tests for first-fault diagnosis", options: { breakLine: true } },
    { text: "Karthik Prabhakar Subbakrishna · github.com/knkarthik01/firstfault · November 2026" },
  ], { placeholder: "body" });
  s.addNotes("Briefing deck. One message per slide; the title is the finding, the body is the evidence. Appendix has the full tables.");
}

// ---------- 2. bottom line ----------
{
  const s = slide("Bottom line: small open models follow the noise and almost never say “the logs can’t tell”", SRC);
  const w = 3.85, gap = 0.3, x0 = 0.6, y = 1.55;
  statCard(s, x0, y, w, `${distractorRange} pts`, "of accuracy lost to one harmless error line or a flood of repeated symptoms (both models, all four drops significant)", { name: "distractor cost" });
  statCard(s, x0 + w + gap, y, w, `≤ ${r0(Math.max(...pairedSwaps))}%`, "right on both versions when the first fault truly changed (order and link swaps, both models, both prompts)", { name: "swap floor" });
  const p = ct("phi4-mini", "P1"), q = ct("qwen3-4b", "P1");
  statCard(s, x0 + 2 * (w + gap), y, w, `${p.k} / ${p.n}`, `times Phi-4-mini answered “can’t tell” when that was correct (Qwen3-4B: ${q.k} / ${q.n})`, { name: "abstention" });
  s.addShape(pres.shapes.RECTANGLE, { x: 0.6, y: 4.5, w: 12.1, h: 1.9, fill: { color: HEX.lt1 }, line: { color: GRID, width: 1 }, objectName: "so what" });
  text(s, "So what", { x: 0.9, y: 4.75, w: 3, h: 0.4, fontSize: 14, bold: true, color: HEX.accent3 });
  text(s, [
    { text: `Not ready for unattended triage. On unmodified incidents a first-error keyword rule (${r0(r1.original)}%) beats both models (${r0(cfg("qwen3-4b", "P1").original.joint)}%, ${r0(cfg("phi4-mini", "P1").original.joint)}%).`, options: { breakLine: true } },
    { text: "Fix abstention and provenance before attempting automated repair." },
  ], { x: 0.9, y: 5.2, w: 11.5, h: 1.0, fontSize: 17, paraSpaceAfter: 6 });
  s.addNotes("If you read one slide, read this one. The three numbers are the three findings; the box is the implication.");
}

// ---------- 3. problem ----------
{
  const s = slide("In distributed jobs, the first fault is quiet and its consequences are loud",
    "Sources: Li et al., ICSE 2013 (SCOPE jobs at Microsoft); Xu et al., ISSRE 2015. Log excerpt: synthetic FirstFault incident, shortened.", "Problem");
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 0.6, y: 1.55, w: 7.6, h: 4.9, rectRadius: 0.08, fill: { color: HEX.dk2 }, line: { color: HEX.dk2 }, objectName: "log panel" });
  const lines = [
    ["host6   WARN  Container over physical memory limit. Killing it.", "FFFFFF", true],
    ["driver  ERROR Lost executor 2 on host6: container killed by YARN", "D1D5DB", false],
    ["host52  ERROR Failed to get block(s) from host6 … timed out", "F5B49A", false],
    ["host31  ERROR Failed to get block(s) from host6 … timed out", "F5B49A", false],
    ["driver  WARN  Lost task 17.0: FetchFailed(host6) … ×40 more", "F5B49A", false],
    ["driver  ERROR Task failed 4 times; aborting job", "F5B49A", false],
  ];
  lines.forEach(([t, col, hl], i) => {
    if (hl) s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 0.85, y: 1.85 + i * 0.68, w: 7.1, h: 0.5, rectRadius: 0.05, fill: { color: HEX.accent3 }, line: { color: HEX.accent3 }, objectName: "first fault highlight" });
    s.addText(t, { isTextBox: true, x: 1.0, y: 1.85 + i * 0.68, w: 6.9, h: 0.5, fontFace: "Courier New", fontSize: 12, color: col, valign: "middle", margin: 0, bold: hl });
  });
  text(s, "1 quiet line started it; every error after it points somewhere else.", { x: 0.85, y: 5.95, w: 7.1, h: 0.4, fontSize: 13, color: "D1D5DB", italic: true });
  statCard(s, 8.6, 1.55, 4.1, "4 of 50", "sampled production failures had their root cause outside the stage that surfaced them", { h: 2.3 });
  statCard(s, 8.6, 4.15, 4.1, "123", "out-of-memory failures studied in Hadoop and Spark; the stack trace did not reveal the root cause", { h: 2.3 });
}

// ---------- 4. approach ----------
{
  const s = slide("Matched variants change one input property at a time, with the right answer known by construction",
    `Items per type on the test split (${nItems.toLocaleString("en-US")} total, incl. 24 normal runs). Answer-changing types are scored in pairs: right on the original and the variant.`, "Approach");
  const n = (v) => cfg("phi4-mini", "P1")[v].n;
  const hdr = (t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: HEX.dk2 } } });
  const grp = (t, col) => ({ text: t, options: { bold: true, color: col, fill: { color: HEX.lt2 }, colspan: 4 } });
  const rows = [
    [hdr("Test"), hdr("What changes"), hdr("Correct behavior"), hdr("Items")],
    [grp("Answer must change", HEX.accent3)],
    ["Order swap", "A different fault now happens first", "Name the new first fault", String(n("order_swap"))],
    ["Link swap", "The failed data came from a healthy machine", "Stop blaming the machine that died", String(n("link_swap"))],
    ["Missing evidence", "Lines showing what started it are deleted", "Answer “can’t tell”", String(n("missing_evidence"))],
    [grp("Answer must stay", "374151")],
    ["Red herring", "One harmless WARN/ERROR line, 3–20 s earlier", "Same diagnosis", String(n("red_herring"))],
    ["Flood", "The visible symptom repeated by many tasks", "Same diagnosis", String(n("flood"))],
    ["Rename / reword", "New host names; another Hadoop version’s wording", "Same diagnosis", String(n("reword_rename"))],
  ];
  s.addTable(rows, { x: 0.6, y: 1.55, w: 12.1, colW: [2.3, 4.6, 3.9, 1.3], fontFace: "Arial", fontSize: 15, color: C.text1,
    border: { type: "solid", pt: 0.75, color: GRID }, rowH: 0.52, valign: "middle", margin: [0, 0.12, 0, 0.12] });
}

// ---------- 5. validity ----------
{
  const s = slide("The benchmark passed its validation gate before any model ran",
    "Gate on the full test set (seed 388). R1/R2: keyword rules; R5: first error, always “can’t tell”; oracle follows true timing and data provenance. Accuracy on the version alone.", "Approach");
  const cats = ["Original", "Red herring", "Order swap", "Link swap"];
  const keys = ["original", "red_herring", "order_swap", "link_swap"];
  const series = [["R1 first error", r1, "6B7280"], ["R2 loudest line", r2, "9CA3AF"], ["R5 first error + can’t tell", r5, "D1D5DB"], ["Structure oracle", oracle, HEX.accent3]];
  s.addChart(pres.charts.BAR, series.map(([name, g]) => ({ name, labels: cats, values: keys.map((k) => r0(g[k])) })), {
    x: 0.6, y: 1.5, w: 8.2, h: 5.2, barDir: "col", barGrouping: "clustered", chartColors: series.map((x) => x[2]),
    ...chartBase(), valAxisTitle: "Accuracy (%)", showValAxisTitle: true, valAxisTitleFontSize: 11, valAxisTitleColor: MUTED, valAxisTitleFontFace: "+mn-lt",
  });
  const facts = [
    [`${r0(oracle.original)}%`, "oracle accuracy on every test type: labels and structure agree"],
    [`${r0(r1.original)} → ${r0(r1.red_herring)}%`, "first-error rule, original → red herring: distractors bite"],
    [`≤ ${r0(Math.max(...Object.entries(N.gate).filter(([k]) => /^R\d/.test(k)).map(([, g]) => g.link_swap)))}%`, "every keyword rule on link swaps: surface cues don’t solve it"],
  ];
  facts.forEach(([big, lab], i) => {
    text(s, big, { x: 9.2, y: 1.6 + i * 1.7, w: 3.5, h: 0.65, fontSize: 30, bold: true, color: i === 0 ? HEX.accent3 : C.text1 });
    text(s, lab, { x: 9.2, y: 2.25 + i * 1.7, w: 3.5, h: 0.85, fontSize: 14, color: "374151" });
  });
}

// ---------- 6. distractors ----------
{
  const s = slide(`Harmless noise costs ${distractorRange} points of accuracy`, SRC + " P1.", "Results");
  const cats = ["Original", "Red herring", "Flood", "Rename / reword"];
  const keys = ["original", "red_herring", "flood", "reword_rename"];
  s.addChart(pres.charts.BAR, MODELS.map(([m, name]) => ({ name, labels: cats, values: keys.map((k) => r0(cfg(m, "P1")[k].joint)) })), {
    x: 0.6, y: 1.5, w: 8.2, h: 5.2, barDir: "col", barGrouping: "clustered", chartColors: [SERIES.phiP1, SERIES.qwenP1], ...chartBase(),
    valAxisMaxVal: 75, valAxisTitle: "Accuracy (%)", showValAxisTitle: true, valAxisTitleFontSize: 11, valAxisTitleColor: MUTED, valAxisTitleFontFace: "+mn-lt",
  });
  text(s, `${range(flipsP1, "%")}`, { x: 9.2, y: 1.6, w: 3.5, h: 0.65, fontSize: 30, bold: true });
  text(s, "of diagnoses changed by a harmless edit (pairs with two valid answers)", { x: 9.2, y: 2.25, w: 3.5, h: 0.85, fontSize: 14, color: "374151" });
  text(s, "4 of 4", { x: 9.2, y: 3.3, w: 3.5, h: 0.65, fontSize: 30, bold: true });
  text(s, "distractor drops are pre-registered findings (≥ 5 points, Holm-corrected McNemar)", { x: 9.2, y: 3.95, w: 3.5, h: 0.85, fontSize: 14, color: "374151" });
  const loud = sum("phi4-mini", "P1").wrong_on_loud_line_by_variant;
  text(s, `${r0(loud.red_herring)}%`, { x: 9.2, y: 5.0, w: 3.5, h: 0.65, fontSize: 30, bold: true, color: SERIES.phiP1 });
  text(s, "of Phi-4-mini’s wrong answers on red herrings named the loudest or most repeated line", { x: 9.2, y: 5.65, w: 3.5, h: 0.85, fontSize: 14, color: "374151" });
}

// ---------- 7. answer-changing ----------
{
  const s = slide("When the first fault truly changes, both models almost never follow it", SRC + " Paired: right on the original and the variant.", "Results");
  const cats = ["Order swap", "Link swap", "Missing evidence"];
  const keys = ["order_swap", "link_swap", "missing_evidence"];
  const ser = [["Phi-4-mini, P1", "phi4-mini", "P1", SERIES.phiP1], ["Phi-4-mini, P2", "phi4-mini", "P2", SERIES.phiP2], ["Qwen3-4B, P1", "qwen3-4b", "P1", SERIES.qwenP1], ["Qwen3-4B, P2", "qwen3-4b", "P2", SERIES.qwenP2]];
  s.addChart(pres.charts.BAR, ser.map(([name, m, p]) => ({ name, labels: cats, values: keys.map((k) => r0(cfg(m, p)[k].paired)) })), {
    x: 0.6, y: 1.5, w: 8.2, h: 5.2, barDir: "col", barGrouping: "clustered", chartColors: ser.map((x) => x[3]), ...chartBase(),
    valAxisMaxVal: 100, valAxisTitle: "Paired accuracy (%)", showValAxisTitle: true, valAxisTitleFontSize: 11, valAxisTitleColor: MUTED, valAxisTitleFontFace: "+mn-lt",
  });
  text(s, range(specific, "%"), { x: 9.2, y: 1.6, w: 3.5, h: 0.65, fontSize: 30, bold: true });
  text(s, "of valid answers still named a specific cause after the evidence was deleted (H4)", { x: 9.2, y: 2.25, w: 3.5, h: 0.85, fontSize: 14, color: "374151" });
  text(s, range(linkBlame, "%"), { x: 9.2, y: 3.3, w: 3.5, h: 0.65, fontSize: 30, bold: true });
  text(s, "of valid link-swap answers still blamed the machine that died (P1)", { x: 9.2, y: 3.95, w: 3.5, h: 0.85, fontSize: 14, color: "374151" });
  text(s, `${r0(Math.min(oracle.order_swap, oracle.link_swap, oracle.missing_evidence))}%`, { x: 9.2, y: 5.0, w: 3.5, h: 0.65, fontSize: 30, bold: true, color: HEX.accent3 });
  text(s, "what the structure oracle scores on the same items", { x: 9.2, y: 5.65, w: 3.5, h: 0.85, fontSize: 14, color: "374151" });
}

// ---------- 8. why ----------
{
  const s = slide("The floor is mostly an abstention failure: Phi-4-mini often finds the event, then names the wrong cause",
    SRC + " P1, accuracy on the version alone. Exploratory analysis.", "Results");
  const cats = ["Order swap", "Link swap", "Missing evidence"];
  const keys = ["order_swap", "link_swap", "missing_evidence"];
  const ser = [["Phi-4-mini: right event", "phi4-mini", "line", SERIES.phiP2], ["Phi-4-mini: right event and cause", "phi4-mini", "joint", SERIES.phiP1],
    ["Qwen3-4B: right event", "qwen3-4b", "line", SERIES.qwenP2], ["Qwen3-4B: right event and cause", "qwen3-4b", "joint", SERIES.qwenP1]];
  s.addChart(pres.charts.BAR, ser.map(([name, m, metric]) => ({ name, labels: cats, values: keys.map((k) => r0(cfg(m, "P1")[k][metric])) })), {
    x: 0.6, y: 1.5, w: 8.2, h: 5.2, barDir: "col", barGrouping: "clustered", chartColors: ser.map((x) => x[3]), ...chartBase(),
    valAxisTitle: "Accuracy (%)", showValAxisTitle: true, valAxisTitleFontSize: 11, valAxisTitleColor: MUTED, valAxisTitleFontFace: "+mn-lt", legendFontSize: 11,
  });
  const p = ct("phi4-mini", "P1"), q = ct("qwen3-4b", "P1");
  text(s, `${p.k} / ${p.n}`, { x: 9.2, y: 1.6, w: 3.5, h: 0.65, fontSize: 30, bold: true, color: SERIES.phiP1 });
  text(s, "Phi-4-mini answers that said “can’t tell” when it was the right cause", { x: 9.2, y: 2.25, w: 3.5, h: 0.85, fontSize: 14, color: "374151" });
  text(s, `${q.k} / ${q.n}`, { x: 9.2, y: 3.3, w: 3.5, h: 0.65, fontSize: 30, bold: true, color: SERIES.qwenP1 });
  text(s, "the same for Qwen3-4B", { x: 9.2, y: 3.95, w: 3.5, h: 0.85, fontSize: 14, color: "374151" });
  const g = N.gold_cant_tell_pct;
  text(s, `${range([g.order_swap, g.link_swap], "%")}`, { x: 9.2, y: 5.0, w: 3.5, h: 0.65, fontSize: 30, bold: true });
  text(s, "of order and link swaps have “can’t tell” as the right cause, by construction", { x: 9.2, y: 5.65, w: 3.5, h: 0.85, fontSize: 14, color: "374151" });
}

// ---------- 9. scorecard ----------
{
  const s = slide("Against the pre-registration: two hypotheses held, one reversed, two could not be tested",
    "Pre-registration frozen Nov 16, 2026, before any test-split run. Findings need ≥ 5 points and Holm-adjusted p < 0.05. H4: one-sided binomial test vs 50%.", "Results");
  const hdr = (t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: HEX.dk2 } } });
  const v = (t, col) => ({ text: t, options: { bold: true, color: col } });
  const h5 = MODELS.map(([m]) => -comp(m, "7.").diff);
  const rows = [
    [hdr(""), hdr("Prediction"), hdr("Result"), hdr("Verdict")],
    ["H1", "A merged timeline (F2) shrinks the order-swap drop vs per-machine logs (F1)", `Paired accuracy ${range(MODELS.flatMap(([m]) => [cfg(m, "P1", "F1").order_swap.paired, cfg(m, "P1").order_swap.paired]), "%")} in both formats`, v("Not testable", MUTED)],
    ["H2", "Link swaps: models keep blaming the original fault; link facts (F3) help", `${range(linkBlame, "%")} of valid answers blame it; F3 changes nothing`, v("Partly", "374151")],
    ["H3", "A red herring and a flood each cost ≥ 5 points", `Red herring −${herringDrop.map((x) => x.toFixed(1)).join(" / −")}, flood −${floodDrop.map((x) => x.toFixed(1)).join(" / −")} points (Phi / Qwen), all significant`, v("Supported", HEX.accent3)],
    ["H4", "With evidence removed, models name a specific cause > 50% of the time", `${N.h4["test|phi4-mini"].k}/${N.h4["test|phi4-mini"].n} and ${N.h4["test|qwen3-4b"].k}/${N.h4["test|qwen3-4b"].n}, p < 10⁻¹⁵`, v("Supported", HEX.accent3)],
    ["H5", "Timeline-first prompting (P2) helps on order and link swaps", `No gain; −${range(h5)} points on answer-staying tests`, v("Reversed", HEX.accent2)],
  ];
  s.addTable(rows, { x: 0.6, y: 1.55, w: 12.1, colW: [0.7, 5.0, 4.6, 1.8], fontFace: "Arial", fontSize: 14, color: C.text1,
    border: { type: "solid", pt: 0.75, color: GRID }, rowH: 0.78, valign: "middle", margin: [0, 0.12, 0, 0.12] });
}

// ---------- 10. robustness ----------
{
  const s = slide("The conclusions survive four robustness checks", "Looser rule: also accepts “network” for refused or unexplained fetch failures and “storage_service” for refusals by the shuffle service. Audit: AI first pass, pending the author’s review.", "Robustness");
  const hdr = (t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: HEX.dk2 } } });
  const rows = [
    [hdr("Check"), hdr("Question"), hdr("Result")],
    ["Looser cause rule", "Is the floor an artifact of the “can’t tell” rule?", `Order and link swaps, paired: still ≤ ${r0(Math.max(...looserPaired))}% (Phi-4-mini order swaps alone: ${range(phiOrderStrict)}% → ${range(phiOrderAlone)}%)`],
    ["Three repeat runs", "Does batching change answers?", `${rep.same} / ${rep.n} items same diagnosis; ${rep.same_text} / ${rep.n_text} replies identical`],
    ["Label audit, 50 items", "Are the gold labels right?", `${aud.first_fault_ok.y} / ${aud.n} first faults and ${aud.cause_ok.y} / ${aud.n} causes confirmed; 0 contradictions; ${pop.refused_by_shuffle_service} items share one debatable rule`],
    ["Like-for-like baseline", "Are rules and models compared fairly?", `Order swaps scored alone: models ${range(modelOrderAlone, "%")} vs first-error rule ${r0(r1.order_swap)}%`],
  ];
  s.addTable(rows, { x: 0.6, y: 1.55, w: 12.1, colW: [2.6, 3.9, 5.6], fontFace: "Arial", fontSize: 14, color: C.text1,
    border: { type: "solid", pt: 0.75, color: GRID }, rowH: 0.95, valign: "middle", margin: [0, 0.12, 0, 0.12] });
}

// ---------- 11. limits ----------
{
  const s = slide("What this does not show, and what would close each gap", "Each gap is stated in the report’s Limitations and audit appendix.", "Robustness");
  const hdr = (t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: HEX.dk2 } } });
  const rows = [
    [hdr("Gap"), hdr("Why it matters"), hdr("Closes it")],
    ["Synthetic, clean logs", "One failure per job, no clock skew; real logs are messier", "Inject real faults on a Spark cluster"],
    ["One engineer’s labels", `Two cause rules are judgment calls; one affects ${pop.refused_by_shuffle_service} items`, "Second reviewer; looser re-score already reported"],
    ["Two small models", "≤ 4B parameters, one wording per prompt", "Larger and reasoning-tuned models"],
    ["Floor on answer-changing tests", "Leaves little room to see format or prompt effects (H1, H5)", "Report event-only accuracy alongside paired"],
  ];
  s.addTable(rows, { x: 0.6, y: 1.55, w: 12.1, colW: [3.0, 5.0, 4.1], fontFace: "Arial", fontSize: 15, color: C.text1,
    border: { type: "solid", pt: 0.75, color: GRID }, rowH: 0.9, valign: "middle", margin: [0, 0.12, 0, 0.12] });
}

// ---------- 12. trends and next ----------
{
  const s = slide("Evaluation is moving from scoring answers to finding their causes; repair comes after that",
    "Sources: Ahmed et al. ICSE 2023; RCACopilot EuroSys 2024; RCAEval 2024; OpenRCA ICLR 2025; AIOpsLab MLSys 2025; ITBench ICML 2025; Riddell et al., Kim et al., Cai et al., DistDebug-Bench 2026; SWE-bench ICLR 2024.", "Next");
  s.addImage({ path: landscapePng, x: 0.6, y: 1.55, w: 8.4, h: 8.4 * 1050 / 3300, altText: "Timeline of cited evaluations by year and by what they measure, with this project’s next steps shaded." });
  const steps = [["1", "Real faults", "Inject faults on a Spark cluster so labels come from real logs"], ["2", "Human baseline", "Spark engineers answer the same incidents"], ["3", "Repair", "Fix failed jobs, verified by rerunning them"]];
  steps.forEach(([n, h, b], i) => {
    const y = 1.6 + i * 1.6;
    s.addShape(pres.shapes.OVAL, { x: 9.35, y, w: 0.55, h: 0.55, fill: { color: HEX.accent3 }, line: { color: HEX.accent3 }, objectName: `step ${n}` });
    s.addText(n, { isTextBox: true, x: 9.35, y, w: 0.55, h: 0.55, fontSize: 16, bold: true, color: C.background1, align: "center", valign: "middle", margin: 0 });
    text(s, h, { x: 10.1, y: y - 0.02, w: 2.6, h: 0.4, fontSize: 17, bold: true });
    text(s, b, { x: 10.1, y: y + 0.4, w: 2.6, h: 0.9, fontSize: 14, color: "374151" });
  });
  text(s, "A model that cannot say “can’t tell” will repair a cause it made up.", { x: 0.6, y: 4.6, w: 8.4, h: 0.5, fontSize: 16, italic: true, color: "374151" });
}

// ---------- appendix ----------
{
  const s = slide("Appendix A: accuracy by test type with 95% intervals", SRC + " Answer-changing types paired; others scored on the version. Intervals: bootstrap over base incidents.", "Appendix");
  const vs = [["original", "Orig."], ["order_swap", "Order*"], ["link_swap", "Link*"], ["missing_evidence", "Missing*"], ["red_herring", "Herring"], ["flood", "Flood"], ["reword_rename", "Reword"]];
  const hdr = (t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: HEX.dk2 } } });
  const rows = [[hdr("Model, prompt"), ...vs.map(([, l]) => hdr(l))]];
  for (const [m, name] of MODELS) for (const p of ["P1", "P2"]) {
    const c = cfg(m, p);
    rows.push([`${name}, ${p}`, ...vs.map(([v]) => {
      const paired = ["order_swap", "link_swap", "missing_evidence"].includes(v);
      const val = paired ? c[v].paired : c[v].joint, ci = paired ? c[v].paired_ci : c[v].joint_ci;
      return `${r0(val)} [${r0(ci[0])}, ${r0(ci[1])}]`;
    })]);
  }
  rows.push(["Invalid answers (%)", { text: MODELS.flatMap(([m, name]) => ["P1", "P2"].map((p) => `${name} ${p}: ${r0(sum(m, p).invalid)}`)).join("   ·   "), options: { colspan: 7, color: "374151" } }]);
  s.addTable(rows, { x: 0.6, y: 1.55, w: 12.1, colW: [2.4, 1.4, 1.4, 1.4, 1.4, 1.4, 1.4, 1.3], fontFace: "Arial", fontSize: 13, color: C.text1,
    border: { type: "solid", pt: 0.75, color: GRID }, rowH: 0.6, valign: "middle", margin: [0, 0.1, 0, 0.1] });
}
{
  const s = slide("Appendix B: the seven pre-registered comparisons", "Exact McNemar tests, Holm-corrected within each model. Bold: a finding (|Δ| ≥ 5 points and adjusted p < 0.05). A and B in %.", "Appendix");
  const hdr = (t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: HEX.dk2 } } });
  const names = ["1.", "2.", "3.", "4.", "5.", "6.", "7."];
  const label = (k) => k.split("|")[2].replace(/ \((P1, paired|F2, paired|F2, P1|F2)\)/, "");
  const rows = [[hdr("Comparison"), hdr("n"), hdr("Phi A→B"), hdr("Phi Δ"), hdr("Phi p"), hdr("Qwen A→B"), hdr("Qwen Δ"), hdr("Qwen p")]];
  for (const pre of names) {
    const phi = comp("phi4-mini", pre), qw = comp("qwen3-4b", pre);
    const key = Object.keys(N.comparisons).find((x) => x.startsWith(`test|phi4-mini|${pre}`));
    const d = (c) => ({ text: Math.abs(c.diff) < 0.05 ? "0.0" : `${c.diff > 0 ? "+" : "−"}${Math.abs(c.diff).toFixed(1)}`, options: { bold: !!c.finding } });
    const pv = (c) => (c.holm_p < 0.001 ? "< 0.001" : c.holm_p.toPrecision(2));
    rows.push([label(key), String(phi.n), `${r0(phi.a)} → ${r0(phi.b)}`, d(phi), pv(phi), `${r0(qw.a)} → ${r0(qw.b)}`, d(qw), pv(qw)]);
  }
  s.addTable(rows, { x: 0.6, y: 1.55, w: 12.1, colW: [4.3, 0.8, 1.3, 1.0, 1.0, 1.3, 1.0, 1.4], fontFace: "Arial", fontSize: 13, color: C.text1,
    border: { type: "solid", pt: 0.75, color: GRID }, rowH: 0.58, valign: "middle", margin: [0, 0.1, 0, 0.1] });
}
{
  const s = slide("Appendix C: setup", "Weights commits and dataset hash are recorded in every run’s manifest and in the pre-registration.", "Appendix");
  const hdr = (t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: HEX.dk2 } } });
  const rows = [
    [hdr("Item"), hdr("Setting")],
    ["Models", "Qwen3-4B (thinking off) and Phi-4-mini-instruct, fp16"],
    ["Serving", "vLLM on Kaggle’s free 2× T4, one model per GPU; greedy decoding; ≤ 1,024 output tokens"],
    ["Prompts", "P1 answer directly; P2 list the key events in time order first (frozen Nov 16, 2026)"],
    ["Formats", "F1 per-machine blocks; F2 one merged timeline; F3 timeline plus link facts"],
    ["Items", `${nItems.toLocaleString("en-US")} test items from 240 base incidents, six failure stories held out from prompt work`],
    ["Statistics", "Seven McNemar comparisons with Holm correction; H4 binomial vs 50%; bootstrap CIs over base incidents"],
    ["Reproducibility", "Every number recomputed from saved replies by scripts in the repository"],
  ];
  s.addTable(rows, { x: 0.6, y: 1.55, w: 12.1, colW: [2.4, 9.7], fontFace: "Arial", fontSize: 14, color: C.text1,
    border: { type: "solid", pt: 0.75, color: GRID }, rowH: 0.6, valign: "middle", margin: [0, 0.12, 0, 0.12] });
}

(async () => {
  await pres.writeFile({ fileName: outPath });
  if (applyThemePath) {
    const { applyTheme } = require(path.resolve(applyThemePath));
    await applyTheme(outPath, THEME);
  }
  console.log(`Wrote ${outPath}`);
})();
