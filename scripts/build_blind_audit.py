"""Generate a self-contained offline human-review packet for the frozen test split.

No external services or raw customer data. The reviewer commits a diagnosis
before revealing the construction label; exported JSON is compatible with
the existing audit_merge review rows, with additional independent judgments.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from firstfault import audit, generator as G
from firstfault.formats import f3_timeline_links
from firstfault.schema import CAUSES

TEMPLATE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>FirstFault human audit</title><style>
:root{color-scheme:light;--ink:#172335;--muted:#566477;--accent:#176866;--line:#d9dfe6;--bg:#f5f8fa}
*{box-sizing:border-box}body{margin:0;background:var(--bg);font:15px system-ui,sans-serif;color:var(--ink)}
header,main{max-width:1250px;margin:auto;padding:20px}header{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
h1{font-size:24px;margin:0}h2{font-size:16px;margin:0 0 12px}p{margin:6px 0 12px;line-height:1.5}
button,select,input,textarea{font:inherit}button{border:1px solid var(--line);background:white;color:var(--ink);padding:10px 14px;border-radius:8px;cursor:pointer}button.primary{background:var(--accent);color:white;border-color:var(--accent)}button:disabled{opacity:.45;cursor:not-allowed}label{display:block;font-weight:600;margin:12px 0 5px}input,select,textarea{width:100%;padding:9px;border:1px solid var(--line);border-radius:6px;background:white;color:var(--ink)}
.progress{height:8px;background:#e1e6ea;border-radius:6px;margin:8px 0 18px;overflow:hidden}.progress div{height:100%;background:var(--accent)}
.layout{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(300px,1fr);gap:16px}.panel{border:1px solid var(--line);border-radius:12px;background:white;padding:16px;min-width:0}
pre{font:12px/1.6 ui-monospace,monospace;white-space:pre-wrap;overflow-wrap:anywhere;margin:0;background:#f5f7fa;padding:12px;border-radius:8px;max-height:64vh;overflow:auto}
.small{color:var(--muted);font-size:13px}.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
#gold{margin-top:14px;padding-top:14px;border-top:1px solid var(--line)}#gold pre{max-height:28vh}.nav{display:flex;justify-content:space-between;margin-top:16px;gap:8px}
fieldset{border:none;padding:0;margin:0}fieldset label{font-weight:500}#msg{color:var(--accent);min-height:20px}.hide{display:none}
@media(max-width:760px){header,main{padding:12px}.layout{grid-template-columns:1fr}pre{max-height:50vh}}
</style></head><body>
<header><div><h1>FirstFault · independent label audit</h1><p class="small">Frozen v1 test sample · 50 synthetic incidents · offline</p></div><button id="export" class="primary">Download review JSON</button></header>
<main><div class="row"><strong id="progressText"></strong><span class="small" id="itemId"></span></div><div class="progress"><div id="bar"></div></div>
<p>Read the merged timeline and recorded data links. Commit your own diagnosis before revealing the generated label. If a diagnosis is uncertain, say so. Do not treat the generated answer as authoritative.</p><details style="margin-bottom:12px"><summary>Cause definitions</summary><p>Memory: memory exhaustion; disk: full or failing local disk; network: timeout or no route between live machines; process_lost: a logged reason for process termination; storage_service: unavailable storage or shuffle service; cant_tell: a causal chain exists but the start or reason is not visible; no_fault: no failure. A plain refusal or unexplained executor loss does not establish a specific cause.</p></details>
<div class="layout"><section class="panel"><h2>Incident timeline and links</h2><pre id="logs"></pre></section>
<section class="panel"><h2>Independent diagnosis</h2><label for="reviewer">Reviewer name or initials</label><input id="reviewer" placeholder="Your initials">
<label for="fault">First fault event ID (or none / unsure)</label><input id="fault" placeholder="E123">
<label for="cause">Cause</label><select id="cause"></select>
<label for="evidence">Relevant event IDs (optional)</label><input id="evidence" placeholder="E123, E456">
<label for="blindNote">Reasoning / uncertainty (optional)</label><textarea id="blindNote" rows="2"></textarea>
<button id="reveal" class="primary" style="margin-top:12px">Commit diagnosis and reveal label</button>
<div id="gold" class="hide"><h2>Generated label and required evidence</h2><pre id="goldText"></pre>
<fieldset id="judgments"></fieldset><label for="notes">Review notes / alternative defensible diagnosis</label><textarea id="notes" rows="3"></textarea>
<button id="save" class="primary" style="margin-top:12px">Save review</button></div><p id="msg" class="small" aria-live="polite"></p></section></div>
<div class="nav"><button id="prev">Previous</button><button id="next">Next</button></div>
<p class="small">Progress is stored in this browser if available. Download JSON regularly to preserve partial work. No results are transmitted. Dataset identity: <span id="hash"></span>.</p></main>
<script id="data" type="application/json">__DATA__</script>
<script>
const data=JSON.parse(document.getElementById("data").textContent), items=data.items, $=x=>document.getElementById(x);
let saved={},drafts={}, index=0, reviewer="";
try{const state=JSON.parse(localStorage.getItem("firstfault-audit-"+data.hash)||"{}");saved=state.saved||{};drafts=state.drafts||{};reviewer=state.reviewer||""}catch(e){}
const questions=[["plausible","Plausible for a Spark-on-YARN job?"],["first_fault_ok","Generated first fault defensible?"],["cause_ok","Generated cause correct under the cause rules?"],["evidence_ok","Required evidence correctly represents the causal steps?"],["other_defensible_first_fault","Another first fault is defensible?"]];
function persist(){try{localStorage.setItem("firstfault-audit-"+data.hash,JSON.stringify({saved,drafts,reviewer}))}catch(e){}}
function opt(el,value,label){const o=document.createElement("option");o.value=value;o.textContent=label;el.append(o)}
opt($("cause"),"","Select cause");for(const c of [...data.causes,"unsure"])opt($("cause"),c,c);
for(const [k,q] of questions){const l=document.createElement("label");l.textContent=q;l.htmlFor=k;const s=document.createElement("select");s.id=k;opt(s,"","Select");opt(s,k==="other_defensible_first_fault"?"yes":"y","Yes");opt(s,k==="other_defensible_first_fault"?"no":"n","No");opt(s,"?","Unsure");$("judgments").append(l,s)}
function refresh(){
 const it=items[index], r=saved[it.item]||drafts[it.item]||{}, count=Object.keys(saved).length;
 $("progressText").textContent=count+" / "+items.length+" reviews saved";$("bar").style.width=(count/items.length*100)+"%";
 $("itemId").textContent="Item "+(index+1)+" of "+items.length+" · "+(r.revealed?it.incident_id:"");
 $("logs").textContent=it.timeline;$("reviewer").value=reviewer;$("fault").value=r.blind_first_fault||"";$("cause").value=r.blind_cause||"";
 $("evidence").value=r.blind_evidence||"";$("blindNote").value=r.blind_note||"";$("notes").value=r.note||"";
 $("goldText").textContent=it.gold;$("gold").classList.toggle("hide",!r.revealed);
 for(const f of ["fault","cause","evidence","blindNote"])$(f).disabled=!!r.revealed;
 $("reveal").disabled=!!r.revealed;for(const [k] of questions)$(k).value=r.answers?.[k]||"";
 $("prev").disabled=index===0;$("next").disabled=index===items.length-1;$("msg").textContent=saved[it.item]?"Review saved.":"";
}
$("reviewer").addEventListener("input",()=>{reviewer=$("reviewer").value;persist()});
$("reveal").onclick=()=>{
 const it=items[index], fault=$("fault").value.trim(),cause=$("cause").value;
 if(!reviewer.trim()||!fault||!cause){$("msg").textContent="Enter reviewer, first fault and cause (or unsure).";return}
 drafts[it.item]={item:it.item,incident_id:it.incident_id,reviewer,blind_first_fault:fault,blind_cause:cause,
 blind_evidence:$("evidence").value,blind_note:$("blindNote").value,revealed:true,answers:{}};
 persist();refresh()
};
$("save").onclick=()=>{
 const it=items[index],r=saved[it.item]||drafts[it.item];if(!r?.revealed)return;
 const answers=Object.fromEntries(questions.map(([k])=>[k,$(k).value]));
 if(Object.values(answers).some(v=>!v)){$("msg").textContent="Please answer each review question.";return}
 saved[it.item]={...r,answers,note:$("notes").value,reviewed_at:new Date().toISOString(),dataset_sha256:data.hash};
 delete drafts[it.item];persist();refresh();
};
$("prev").onclick=()=>{if(index>0){index--;refresh()}};$("next").onclick=()=>{if(index+1<items.length){index++;refresh()}};
$("export").onclick=()=>{const blob=new Blob([JSON.stringify(Object.values(saved),null,2)],{type:"application/json"});const url=URL.createObjectURL(blob);const a=document.createElement("a");a.href=url;a.download="firstfault-human-reviews.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)};
$("hash").textContent=data.hash;refresh();
</script></body></html>"""


def build(out: Path):
    items = G.build(G.TEST_TEMPLATES, 240, 388, "test")
    chosen = audit.sample(items, 50, 388)
    rows = []
    for i, inc in enumerate(chosen, 1):
        gold = inc.meta["gold"]
        ids = ", ".join(gold["first_fault"])
        required = "\n".join(" / ".join(audit.lines_for(inc, group)) for group in gold["required"])
        rows.append({"item": f"A{i:02d}", "incident_id": inc.incident_id, "timeline": f3_timeline_links(inc),
                     "gold": f"First fault: {ids}\nCause: {gold['cause']}\nRequired evidence:\n{required}"})
    data = json.dumps({"hash": G.dataset_hash(items), "causes": sorted(CAUSES), "items": rows}, ensure_ascii=False)
    out.write_text(TEMPLATE.replace("__DATA__", data.replace("<", "\\u003c")), encoding="utf-8")
    print(out, len(rows), "items")

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    build(p.parse_args().out)
