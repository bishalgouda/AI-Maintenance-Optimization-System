"use strict";

function healthCard(a) {
 const h=a.health;
 if(!h)return empty("Health unavailable for this assessment.");
 const tone=h.status==="critical"?"bad":h.status==="watch"?"warn":"good";
 const points=h.penalties;
 return `<div class="healthline">
  <div class="row spread"><strong>${fmt(h.score,1)} / 100</strong>${badge(h.status,tone)}${badge(h.priority+" priority")}</div>
  <progress aria-label="Heuristic health score" value="${h.score}" max="100" class="${tone}"></progress>
  <small>Heuristic health index · model ${esc(a.model_version)}</small>
  <p>Points deducted for risk ${fmt(points.risk)}, anomaly ${points.anomaly} and peak deviation ${fmt(points.deviation)}. This index is uncalibrated.</p>
 </div>`;
}

function trendReport(a) {
 if(!a)return "";
 const t=a.trend;
 if(!t)return panel("Recent change",empty("Requires 10 consecutive assessments from one model version."));
 const rows=t.sensors.map(s=>[esc(s.name),fmt(s.recent_mean_z),fmt(s.change_z),
  s.flagged?badge("Increasing deviation","warn"):badge("Below trend trigger")]);
 return panel("Recent change · cycles "+t.first_cycle+"–"+t.last_cycle,
  `<div class="row">${badge(t.rising_risk?"Rising risk":"Below rise trigger",t.rising_risk?"warn":"neutral")}
  <span>Mean risk score change ${fmt(t.risk_delta,4)}</span></div>
  <p>Latest five cycles compared with the previous five. A flag requires a mean at least 2 standard deviations from baseline and an increase in distance of at least 0.5.</p>`+
  table(["Sensor","Recent mean z","Change in z","Trend"],rows));
}

function reviewPlan(snap) {
 const plan=snap.review_plan;
 if(!plan)return "";
 return `<div class="item"><div class="row"><b>Evidence review</b>${badge(plan.priority+" priority")}</div>
  <p>${esc(plan.reasons.join(" "))}</p>
  ${plan.steps.length?`<h3>${esc(plan.review_type)} · rule-based review</h3>`+
   plan.steps.map(step=>`<p>${esc(step.text)} <small>[${esc(step.citation)}]</small></p>`).join(""):empty("No curated inspection evidence available.")}
  <small>Educational review only. Engineer approval required before recording an action.</small></div>`;
}

function knowledgePage() {
 const result=state.searchResult;
 const query=panel("Search maintenance evidence",`<form id="knowledgeSearch" class="row">
  <label>FD001 search<input name="q" required minlength="2" maxlength="500" value="${esc(result?.query||"")}" placeholder="Compressor pressure drift"></label>
  <button class="primary">Search evidence</button></form>`+
  (result?`<p>Minimum cosine ${fmt(result.minimum_cosine)} · index ${esc(result.index_version.slice(0,12))}</p>`+evidenceList(result.evidence):""));
 const upload=isAdmin()?panel("Publish FD001 reference",`<form id="publishReference">
  <div class="row"><label>Document code<input name="code" pattern="[A-Z0-9_\\-]{1,48}" placeholder="COMP-01" required></label>
  <label>Title<input name="title" required maxlength="120"></label>
  <label>Category<select name="kind"><option value="manual">Manual</option><option value="sop">SOP</option><option value="troubleshooting">Troubleshooting</option></select></label></div>
  <p>Reuse a code to publish a revision. Uploaded content is untrusted reference material.</p>
  <div class="row"><label>PDF or UTF-8 text · up to 4 MiB<input name="file" type="file" accept=".pdf,.txt" required></label>
  <button class="primary">Publish document</button></div></form>`):"";
 const rows=(state.documents||[]).map(d=>[esc(d.id.slice(7)),esc(d.title),esc(d.kind),d.revision,
  esc(d.filename),d.chunks,esc(d.uploaded_at),badge(d.state,d.state==="active"?"good":"neutral"),
  isAdmin() && d.state==="active"?`<button data-archive="${esc(d.id)}/${d.revision}">Archive</button>`:""]);
 $("content").innerHTML=query+upload+panel("Uploaded revisions",table(["Code","Title","Type","Revision","Source","Chunks","Uploaded","State",""],rows));
}

async function refreshKnowledge() {
 state.searchResult=null;
 state.documents=await api("/knowledge/documents");
 knowledgePage();
}

document.addEventListener("submit",event=>{
 const form=event.target;
 if(!["knowledgeSearch","publishReference"].includes(form.id))return;
 event.preventDefault();
 const data=new FormData(form);
 task(async()=>{
  if(form.id==="knowledgeSearch") {
   state.searchResult=await api("/knowledge/search?"+new URLSearchParams(data));
   knowledgePage();
   return;
  }
  const file=data.get("file");
  if(file.size>4194304)throw Error("Choose a file up to 4 MiB.");
  const params=new URLSearchParams({filename:file.name,title:data.get("title"),kind:data.get("kind")});
  await api("/knowledge/documents/"+encodeURIComponent(data.get("code"))+"?"+params,"PUT",file);
  await refreshKnowledge();
 },"Processing knowledge…");
});
document.addEventListener("click",event=>{
 const button=event.target.closest("[data-archive]");
 if(!button || !confirm("Archive this revision? Saved evidence will remain accessible."))return;
 task(async()=>{
  await api("/knowledge/documents/"+button.dataset.archive,"DELETE");
  await refreshKnowledge();
 });
});

function reviewQueue() {
 if(!canMaintain())return "";
 const order={elevated:0,attention:1,routine:2};
 const queue=state.fleet.filter(m=>m.active && m.assessments.at(-1)?.health)
  .map(m=>({machine:m,assessment:m.assessments.at(-1)}))
  .sort((a,b)=>order[a.assessment.health.priority]-order[b.assessment.health.priority] ||
               a.assessment.health.score-b.assessment.health.score || a.machine.id-b.machine.id);
 if(!queue.length)return "";
 const rows=queue.map(({machine:m,assessment:a})=>[
  `<button class="link" data-triage="${m.id}">${esc(m.code)}</button>`, a.cycle,
  badge(a.health.priority,a.health.priority==="elevated"?"bad":a.health.priority==="attention"?"warn":"good"),
  fmt(a.health.score),fmt(a.failure_score,4),esc(a.model_version)]);
 return panel("Maintenance priority · latest assessed cycles",
  table(["Active machine","Cycle","Review priority","Health","Risk score","ML model"],rows));
}

document.addEventListener("click",event=>{
 const button=event.target.closest("[data-triage]");
 if(!button || state.busy)return;
 const selected=state.fleet.find(m=>m.id===Number(button.dataset.triage));
 task(async()=>{
  state.machine=selected;
  $("machine").value=selected.id;
  state.index=selected.readings.findIndex(r=>r.id===selected.assessments.at(-1).reading_id);
  await navigate("assistant");
 });
});
