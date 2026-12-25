"use strict";
const $ = id => document.getElementById(id);
const esc = value => String(value ?? "").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmt = (v,n=3) => Number.isFinite(v) ? Number(v.toFixed(n)).toLocaleString("en-US",{maximumFractionDigits:n}) : "—";
const channels = {
 sensor_2:["LPC outlet temperature","°R"],sensor_3:["HPC outlet temperature","°R"],
 sensor_4:["LPT outlet temperature","°R"],sensor_7:["HPC outlet total pressure","psia"],
 sensor_11:["HPC outlet static pressure","psia"],sensor_15:["Bypass ratio","ratio"]
};
const pages = {knowledge:["◫","Knowledge","Knowledge base"],machines:["▦","Machines","Machine directory"],users:["☷","Users","User management"],overview:["▦","Overview","Operations overview"],monitor:["∿","Monitoring","Machine monitoring"],
 analytics:["⌁","Analytics","Predictive analytics"],assistant:["✧","AI assistant","Maintenance assistant"],
 reviews:["▤","Reviews","Engineer reviews"],history:["◷","History","Maintenance history"]};
const state = {page:"overview",fleet:[],machine:null,index:0,sensor:"sensor_4",charts:[],timer:null,speed:1,
 snapshots:[],snapshotId:null,revision:0,busy:false};
let token=sessionStorage.getItem("fd_token");
const machine=()=>state.machine;
const reading=()=>machine()?.readings[state.index];
const assessment=()=>machine()?.assessments.find(a=>a.reading_id===reading()?.id);
const badge=(s,t="neutral")=>`<span class="badge ${t}">${esc(s)}</span>`;
const panel=(title,body,right="")=>`<article class="panel"><div class="panelhead"><h2>${esc(title)}</h2>${right}</div>${body}</article>`;
const empty=t=>`<p>${esc(t)}</p>`;
const option=(value,label,selected)=>`<option value="${esc(value)}" ${selected?"selected":""}>${esc(label)}</option>`;
const link=(act,label,id)=>`<button class="link" data-act="${act}" data-id="${id}">${esc(label)}</button>`;
function table(headers,rows){return rows.length?`<div class="scroll"><table><thead><tr>${headers.map(h=>`<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>${rows.map(r=>"<tr>"+r.map(cell=>"<td>"+cell+"</td>").join("")+"</tr>").join("")}</tbody></table></div>`:empty("No records available.");}
function message(text){$("message").textContent=text;}
function stop(){clearInterval(state.timer);state.timer=null;}
function clearCharts(){state.charts.forEach(c=>c.destroy());state.charts=[];}
function signout(msg=""){stop();clearCharts();state.revision++;token=null;sessionStorage.removeItem("fd_token");state.identity=null;state.documents=[];state.searchResult=null;state.directory=[];state.users=[];state.filters={};state.page="overview";state.fleet=[];state.machine=null;state.snapshots=[];$("content").replaceChildren();$("workspace").hidden=true;$("login").hidden=false;$("password").value="";$("loginmsg").textContent=msg;if($("registration").open)$("registration").close();}
async function api(path,method="GET",body){
 const active=token;
 let res;
 try{res=await fetch("/api"+path,{method,cache:"no-store",headers:{"Content-Type":body instanceof File?(body.name.toLowerCase().endsWith(".txt")?"text/plain":"application/pdf"):"application/json",...(active?{Authorization:"Bearer "+active}:{})},body:body instanceof File?body:body===undefined?undefined:JSON.stringify(body)});}
 catch{throw Error("Cannot reach the backend. Check the server and retry.");}
 if(res.status===401 && path!=="/auth/login" && active===token){signout("Session expired. Please sign in again.");throw Error("Session expired.");}
 let data;try{data=await res.json();}catch{throw Error("Unexpected backend response ("+res.status+").");}
 if(!res.ok){const detail=data.detail;throw Error(typeof detail==="string"?detail:Array.isArray(detail)?detail.map(x=>x.msg).join(" · "):"Request failed ("+res.status+").");}
 return data;
}
async function all(path,key){
 const rows=[];let after=0;
 while(true){const batch=await api(path+"?limit=500&after_"+key+"="+after);rows.push(...batch);if(batch.length<500)return rows;after=batch.at(-1)[key];}
}
async function loadFleet(preferred=machine()?.id,cycle=reading()?.cycle){
 const list=await api("/machines");
 const loaded=await Promise.all(list.map(async m=>{
  const base="/machines/"+m.id;
  const [readings,assessments,recs,actions]=await Promise.all([all(base+"/readings","cycle"),all(base+"/assessments","cycle"),canMaintain()?all(base+"/recommendations","id"):[],canMaintain()?all(base+"/maintenance","id"):[]]);
  return {...m,readings,assessments,recs,actions};
 }));
 if(!token)return;
 state.fleet=loaded;state.machine=loaded.find(m=>m.id===preferred)||loaded.find(m=>m.code==="NASA-FD001-HIST-100")||loaded[0];
 const rs=machine()?.readings||[];const idx=rs.findIndex(r=>r.cycle===cycle);state.index=idx<0?Math.max(0,rs.length-1):idx;
 $("machine").innerHTML=loaded.map(m=>option(m.id,m.code,m===machine())).join("")||option("","No machines",true);
 await loadSnapshots();await loadManagement();render();
}
async function loadSnapshots(){
 const rev=++state.revision;state.snapshots=[];state.snapshotId=null;
 if(state.page!=="assistant" || !assessment())return;
 const snaps=await api("/assessments/"+assessment().id+"/evidence");
 if(rev===state.revision){state.snapshots=snaps;state.snapshotId=snaps.at(-1)?.snapshot_id;}
}
async function task(work,loading="Loading…"){
 if(state.busy)return;
 state.busy=true;stop();$("workspace").inert=true;
 message(loading);
 try{await work();message("");}catch(e){message(e.message);if($("registration").open)$("regmsg").textContent=e.message;else if(token && !state.fleet.length && !["knowledge","users"].includes(state.page))$("content").innerHTML=empty("Data unavailable. Use Refresh to retry.");}
 finally{state.busy=false;$("workspace").inert=false;}
}
function theme(light){
 document.documentElement.classList.toggle("light",light);
 $("theme").querySelector("span").textContent=light?"Dark theme":"Light theme";
 $("theme").setAttribute("aria-label",light?"Dark theme":"Light theme");
 $("theme").title=light?"Switch to dark theme":"Switch to light theme";
}
theme(localStorage.getItem("fd_theme")==="light");
function collapse(value){document.body.classList.toggle("collapsed",value);$("menu").setAttribute("aria-expanded",String(!value));}
collapse(innerWidth<=700);
$("menu").onclick=()=>collapse(!document.body.classList.contains("collapsed"));
$("theme").onclick=()=>{const light=!document.documentElement.classList.contains("light");theme(light);localStorage.setItem("fd_theme",light?"light":"dark");render();};
$("logout").onclick=()=>signout();
async function navigate(page){
 if(!allowedPage(page))return;
 stop();state.page=page;if(innerWidth<=700)collapse(true);
 await loadSnapshots();await loadManagement();render();
}
function updateNav(){ document.querySelector("nav").innerHTML=Object.entries(pages).filter(([key])=>allowedPage(key)).map(([k,[ic,n]])=>`<button data-page="${k}" title="${n}" aria-label="${n}"><i aria-hidden="true">${ic}</i><span>${n}</span></button>`).join("");}
document.querySelector("nav").onclick=e=>{const b=e.target.closest("[data-page]");if(b)task(()=>navigate(b.dataset.page));};
$("credentials").onsubmit=async e=>{
 e.preventDefault();const b=e.target.querySelector("button");b.disabled=true;$("loginmsg").textContent="Signing in…";
 try{const auth=await api("/auth/login","POST",{username:$("username").value,password:$("password").value});
 token=auth.access_token;sessionStorage.setItem("fd_token",token);$("password").value="";state.page="overview";await start();}
 catch(err){$("loginmsg").textContent=err.message;}finally{b.disabled=false;}
};
async function start(){
 try {
  state.identity=await api("/auth/me");
  updateNav();
  document.querySelector(".user").textContent=state.identity.username+" · "+roleNames[state.identity.role];
  $("add").hidden=!canMaintain();
  $("login").hidden=true;$("workspace").hidden=false;await task(()=>loadFleet());
 }catch(error){signout(error.message);}
}
$("refresh").onclick=()=>task(()=>loadFleet());
$("machine").onchange=()=>task(async()=>{state.machine=state.fleet.find(m=>m.id===+$("machine").value);state.index=Math.max(0,machine().readings.length-1);await loadSnapshots();render();});
$("add").onclick=()=>{stop();$("regmsg").textContent="";$("registration").showModal();};
$("cancel").onclick=()=>$("registration").close();
$("regform").onsubmit=e=>{e.preventDefault();const b=e.target.querySelector(".primary");b.disabled=true;task(async()=>{
 const m=await api("/machines","POST",{code:$("code").value,name:$("mname").value,machine_type:$("regtype").value,location:$("reglocation").value,operational_status:$("regstatus").value});
 $("registration").close();$("regform").reset();await loadFleet(m.id);
 }).finally(()=>b.disabled=false);};
function flags(a){return !a?badge("Unassessed"):badge(a.anomaly?"Anomaly":"Within baseline",a.anomaly?"warn":"good")+" "+badge(a.details.elevated_risk?"Elevated risk":"Below risk cutoff",a.details.elevated_risk?"bad":"good");}
function replayPanel(){
 const rs=machine().readings,r=reading(),historic=machine().code==="NASA-FD001-HIST-100";
 if(!r)return panel("Cycle browser",empty("No readings stored for this machine."));
 return panel(historic?"Historical simulation":"Recorded cycles",`<div class="player"><button data-act="reset" aria-label="Reset playback">↺</button><button data-act="prev" aria-label="Previous cycle">‹</button><button class="primary" data-act="play">${state.timer?"Pause":"Play"}</button><button data-act="next" aria-label="Next cycle">›</button><input id="slider" type="range" aria-label="Operating cycle" min="0" max="${rs.length-1}" value="${state.index}"><select id="speed" aria-label="Playback speed">${[0.5,1,2,4].map(n=>option(n,n+"×",state.speed===n)).join("")}</select></div>`,`<span class="cycle">Cycle ${r.cycle} <small>/ ${rs.at(-1).cycle}</small></span>`);
}
function sensorPanel(){
 const r=reading();return panel("Current sensor readings",r?`<div class="sensors">${Object.entries(channels).map(([key,[name,unit]])=>`<div class="sensor"><small>${key}</small><b>${name}</b><strong>${fmt(r.sensors[key])}</strong> <small>${unit}</small></div>`).join("")}</div>`:empty("No sensor readings."));
}
function chartPanel(trend=false){
 const available=trend?machine().assessments.length:reading();
 return panel(trend?"Assessment trends":"Sensor history",available?`<div class="chart"><canvas id="${trend?"riskchart":"sensorchart"}" role="img" aria-label="${trend?"Risk and anomaly scores":"Selected sensor values"} by operating cycle"></canvas></div>`:empty("No chart data."),trend?"":`<select id="sensor" aria-label="Chart sensor">${Object.entries(channels).map(([k,[n]])=>option(k,n,state.sensor===k)).join("")}</select>`);
}
function draw(id,series,ylabel){
 if(!$(id))return;const css=getComputedStyle(document.documentElement),color=k=>css.getPropertyValue(k).trim();
 const datasets=series.map(([label,list,col,dash])=>({label,data:list,borderColor:color(col),backgroundColor:color(col),borderWidth:dash?1:2,pointRadius:list.length===1?3:0,pointHoverRadius:4,borderDash:dash?[4,4]:[],tension:.14}));
 state.charts.push(new Chart($(id),{type:"line",data:{datasets},options:{animation:false,responsive:true,maintainAspectRatio:false,parsing:false,interaction:{mode:"nearest",axis:"x",intersect:false},
 plugins:{legend:{display:series.length>1,labels:{color:color("--muted"),usePointStyle:true,boxWidth:7,font:{size:10}}}},
 scales:{x:{type:"linear",title:{display:true,text:"Operating cycle",color:color("--muted")},grid:{display:false},ticks:{color:color("--muted"),precision:0,maxTicksLimit:7}},y:{title:{display:true,text:ylabel,color:color("--muted")},grid:{color:color("--grid")},ticks:{color:color("--muted"),maxTicksLimit:5}}}}}));
}
function drawCharts(){
 const r=reading();if(!r)return;
 const rs=machine().readings.slice(0,state.index+1),as=machine().assessments.filter(a=>a.cycle<=r.cycle);
 if($("sensorchart"))draw("sensorchart",[[channels[state.sensor][0],rs.map(v=>({x:v.cycle,y:v.sensors[state.sensor]})),"--accent"]],channels[state.sensor][1]);
 if($("riskchart"))draw("riskchart",[["30-cycle risk",as.map(v=>({x:v.cycle,y:v.failure_score})),"--blue"],["Anomaly",as.map(v=>({x:v.cycle,y:v.details.anomaly_score})),"--amber"],["Risk cutoff",as.map(v=>({x:v.cycle,y:v.details.failure_threshold})),"--blue",true],["Anomaly cutoff",as.map(v=>({x:v.cycle,y:v.details.anomaly_threshold})),"--amber",true]],"Model score");
}
function assessmentPanel(){
 const a=assessment(),latest=machine().assessments.at(-1);return panel("Cycle assessment",a?healthCard(a)+`<div class="row">${flags(a)}</div><div class="item"><b>Isolation Forest</b>${fmt(a.details.anomaly_score)} <small> / cutoff ${fmt(a.details.anomaly_threshold)}</small></div><div class="item"><b>30-cycle failure risk</b>${fmt(a.failure_score,5)} <small> / cutoff ${fmt(a.details.failure_threshold)}</small></div><p>Uncalibrated logistic regression score.</p>`:empty("No saved assessment for this reading.")+(latest?'<div class="item"><small>Latest available · Cycle '+latest.cycle+'</small><div>'+flags(latest)+'</div></div>':""));
}
function deviations(a){return a?table(["Sensor","Value","Baseline","Difference","Direction","z-score"],a.details.sensors.map(s=>[esc(s.name)+" · "+esc(s.feature),fmt(s.actual)+" "+esc(s.unit),fmt(s.baseline),fmt(s.difference),esc(s.direction),fmt(s.z_score)])):empty("No saved deviations.");}
function activity(records){return records.length?records.map(t=>`<div class="item"><b>${esc(t.kind)} · #${t.id}</b><p>${esc(t.action)}</p><small>${esc(t.recorded_at)} · Engineer #${t.technician_id}</small></div>`).join(""):empty("No educational actions recorded.");}
function overview(){
 const fleet=state.fleet,latest=fleet.map(m=>m.assessments.at(-1)).filter(Boolean),attention=latest.filter(a=>a.anomaly||a.details.elevated_risk).length;
 const cards=[["Registered machines",fleet.length,"FD001 workspace"],["Requiring attention",attention,latest.length+(latest.length===1?" machine assessed":" machines assessed")],["Pending reviews",fleet.flatMap(m=>m.recs).filter(r=>r.status==="pending").length,"Across registered machines"],["Operating cycle",reading()?.cycle??"—",machine().code]];
 if(!canMaintain())cards.splice(2,1);
 return `<div class="cards">${cards.map(([l,v,s],i)=>`<article class="card"><h3>${l}</h3><strong class="${i===1&&v?"warn":i===3?"good":""}">${esc(v)}</strong><small>${esc(s)}</small></article>`).join("")}</div>`+replayPanel()+`<div class="pair">${chartPanel()}${assessmentPanel()}</div>`+reviewQueue()+(canMaintain()?panel("Recent maintenance activity",activity(fleet.flatMap(m=>m.actions).sort((a,b)=>b.id-a.id).slice(0,3))):"");
}
function monitor(){return replayPanel()+chartPanel()+sensorPanel()+panel("Reading history",table(["Cycle","Reading","Observed at",...Object.keys(channels)],machine().readings.slice().reverse().map(r=>[link("cycle",r.cycle,r.cycle),"#"+r.id,esc(r.observed_at),...Object.keys(channels).map(k=>fmt(r.sensors[k]))])));}
function analytics(){return replayPanel()+`<div class="pair">${chartPanel(true)}${assessmentPanel()}</div>`+trendReport(assessment())+panel("Ranked sensor deviations",deviations(assessment())+empty("Standardized differences from the early-life baseline describe observations; the underlying cause is unknown."))+panel("Assessment history",table(["Cycle","Assessment","Reading","Health","Priority","Anomaly score","30-cycle risk","Classification"],machine().assessments.slice().reverse().map(a=>[link(canMaintain()?"case":"cycle",a.cycle,a.cycle),"#"+a.id,"#"+a.reading_id,fmt(a.health?.score),esc(a.health?.priority),fmt(a.details.anomaly_score),fmt(a.failure_score),flags(a)])));}
function sources(e){return (e.sources||[]).map(s=>/^https:\/\//i.test(s.url)?`<a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(s.title)}</a>`:esc(s.title)).join(" · ");}
function evidenceList(list){return list.length?list.map(e=>`<div class="item"><div class="row spread"><b>${esc(e.title)} ${e.uploaded?badge("Untrusted upload","warn"):""}</b><small>Cosine ${fmt(e.similarity)}</small></div><small>${esc(e.evidence_id)} · ${esc(e.equipment_family)} · rev ${esc(e.revision)}</small><p>${esc(e.excerpt)}</p><small>${sources(e)}</small></div>`).join(""):empty("Insufficient evidence. No qualifying passage was saved.");}
function reportCard(rec){
 const r=rec.report;
 return panel("Saved recommendation #"+rec.id,`<div class="row">${badge(rec.mode==="gemini"?"Gemini-generated":"Evidence-only fallback",rec.mode==="gemini"?"good":"warn")}${badge(rec.status,rec.status==="approved"?"good":rec.status==="rejected"?"bad":"warn")}${badge(r.priority+" priority")}</div><div class="item"><b>${esc(r.condition_summary)}</b><p>${esc(r.ml_explanation)}</p></div>
 ${r.fallback_reason?empty("Fallback reason · "+r.fallback_reason):""}
 <small>ML model ${esc(r.case?.ml_version)} · Review ${esc(rec.status)} · ${esc(rec.reviewed_at||"Awaiting review")}</small><h3>Significant deviations</h3>${r.significant_deviations.map(s=>`<p>${esc(s.name)} · ${fmt(s.actual)} ${esc(s.unit)}, ${esc(s.direction)} baseline by ${fmt(s.absolute_difference)}.</p>`).join("")}
 <div class="item"><b>Suggested review steps</b>${r.inspection_actions.length?r.inspection_actions.map(v=>`<p>${esc(v.educational_review_step)} <small>[${esc(v.evidence_id)}]</small></p>`).join(""):empty("No generated actions. Review the saved observations and sources.")}</div>
 <p>${esc(r.uncertainty)}</p><p class="notice">Human review required · Educational FD001 simulation only.</p>
 <details><summary>Sources and generation details</summary>${evidenceList(r.evidence)}<p>Requested model · ${esc(rec.requested_model)}<br>Provider version · ${esc(rec.provider_version||"Unavailable")}<br>Prompt · ${esc(rec.prompt_version)}<br>Saved · ${esc(rec.created_at)}<br>Snapshot #${rec.snapshot_id} · Assessment #${rec.assessment_id}</p></details>
 <button data-act="openreview" data-id="${rec.id}">Open engineer review</button>`);
}
function assistant(){
 const a=assessment(),r=reading();if(!a)return panel("Assessment required",empty("Select a cycle with a persisted ML assessment in Analytics."));
 const snap=state.snapshots.find(s=>s.snapshot_id===state.snapshotId),rec=snap&&machine().recs.find(v=>v.snapshot_id===snap.snapshot_id);
 const options=state.snapshots.map(s=>option(s.snapshot_id,"Snapshot #"+s.snapshot_id+" · "+s.status,s===snap)).join("");
 return panel("Assessment context",`<p>${esc(machine().code)} · Cycle ${r.cycle} · Reading #${r.id} · Assessment #${a.id}</p><div class="row">${flags(a)} ${link("navanalytics","Change cycle in Analytics",0)}</div>`)+panel("Maintenance evidence",`<div class="row"><button class="primary" data-act="evidence">Retrieve evidence</button>${options?`<select id="snapshot" aria-label="Saved snapshot">${options}</select>`:""}</div>
 ${snap?`<div class="item"><small>Snapshot #${snap.snapshot_id} · ${esc(snap.created_at)}</small></div>${reviewPlan(snap)}${evidenceList(snap.evidence)}${rec?"":'<button class="primary" data-act="recommend">Generate recommendation</button>'}`:empty("Retrieve evidence for this assessment to see applicable sources.")}`)+(rec?reportCard(rec):"");
}
let focusReview=null;
function reviewPage(){
 const recs=machine().recs.slice().reverse(),rec=recs.find(x=>x.id===focusReview)||recs.find(x=>x.status==="pending")||recs[0];
 if(!rec)return panel("Engineer review",empty("No saved recommendations for this machine. Open the assistant to generate one."));
 const cycle=rec.report.case.cycle;
 return panel("Recommendation queue",`<label>Saved recommendation<select id="queue">${recs.map(v=>option(v.id,`#${v.id} · Cycle ${v.report.case.cycle} · ${v.status}`,v===rec)).join("")}</select></label>`)+panel("Engineer decision",`<div class="row spread"><b>Recommendation #${rec.id} · Cycle ${cycle}</b>${badge(rec.status,rec.status==="approved"?"good":rec.status==="rejected"?"bad":"warn")}</div><p>${esc(rec.report.condition_summary)} · ${esc(rec.mode)}</p>${link("trace","Inspect recommendation and evidence",rec.id)}
 <p class="notice">Educational maintenance demonstration. Engineer approval records a simulation decision.</p>
 ${rec.status==="pending"?`<form class="form" id="reviewform" data-id="${rec.id}"><label>Review comment<textarea required maxlength="1500" id="reviewcomment"></textarea></label><div class="row"><button value="approved" class="primary">Approve</button><button value="rejected">Reject</button></div></form>`:`<p>Engineer #${rec.reviewer_id} · ${esc(rec.reviewed_at)}</p><p>${esc(rec.review_comment)}</p>`}`)+
 (rec.status==="approved"?panel("Record educational action",`<form id="actionform" class="form" data-id="${rec.id}"><label>Action type<select id="kind"><option>inspection</option><option>preventive</option><option>corrective</option></select></label><label>Action observed or performed<textarea id="actiontext" required maxlength="1500"></textarea></label><div><button class="primary">Record action</button></div></form>`):"")+panel("Actions for this recommendation",activity(machine().actions.filter(x=>x.recommendation_id===rec.id).reverse()));
}
function historyPage(){
 const m=machine();
 return panel("Maintenance records",table(["Record","Type","Action","Recorded at","Technician","Trace"],m.actions.slice().reverse().map(v=>["#"+v.id,esc(v.kind),esc(v.action),esc(v.recorded_at),"#"+v.technician_id,link("trace","Recommendation #"+v.recommendation_id,v.recommendation_id)])))+
 panel("Recommendation and review history",table(["Cycle","Reading","Assessment","Snapshot","Recommendation","Decision","Reviewed at"],m.recs.slice().reverse().map(v=>[link("trace",v.report.case.cycle,v.id),"#"+v.report.case.reading_id,"#"+v.assessment_id,"#"+v.snapshot_id,link("trace","#"+v.id,v.id),link("openreview",v.status,v.id),esc(v.reviewed_at||"Pending")])))+
 panel("Reading and evidence history",empty("Select a saved assessment to inspect its evidence snapshots, including cases without a recommendation.")+table(["Cycle","Reading","Observed at","Assessment"],m.readings.slice().reverse().map(r=>{
 const a=m.assessments.find(v=>v.reading_id===r.id);return [r.cycle,"#"+r.id,esc(r.observed_at),a?link("case","#"+a.id,r.cycle):"Unassessed"];})));
}
function render(){
 if(!token)return;clearCharts();$("title").textContent=pages[state.page][2];
 $("context").textContent=machine()?machine().name+" · "+machine().family:"FD001 engineering workspace";
 document.querySelectorAll("nav button").forEach(b=>{b.classList.toggle("active",b.dataset.page===state.page);if(b.dataset.page===state.page)b.setAttribute("aria-current","page");else b.removeAttribute("aria-current");});
 if(state.page==="knowledge"){knowledgePage();return;}
 if(state.page==="machines" || state.page==="users"){renderManagement();return;}
 const outputs={overview,monitor,analytics,assistant,reviews:reviewPage,history:historyPage};
 $("content").innerHTML=machine()?outputs[state.page]():panel("No machines registered",empty("Register your first FD001 machine to begin. For the historical demonstration, import engine 100 with the supplied replay script."));
 drawCharts();
}
function step(i){const n=machine().readings.length;if(!n)return;state.index=Math.max(0,Math.min(i,n-1));render();}
function play(){
 if(state.timer){stop();render();return;}
 if(state.index>=machine().readings.length-1)state.index=0;
 state.timer=setInterval(()=>{if(state.index>=machine().readings.length-1){stop();render();return;}step(state.index+1);},1000/state.speed);render();
}
$("content").onchange=e=>{
 if(e.target.id==="slider"){stop();step(+e.target.value);}
 if(e.target.id==="speed"){const running=!!state.timer;stop();state.speed=+e.target.value;if(running)play();else render();}
 if(e.target.id==="sensor"){state.sensor=e.target.value;render();}
 if(e.target.id==="snapshot"){state.snapshotId=+e.target.value;render();}
 if(e.target.id==="queue"){focusReview=+e.target.value;render();}
};
$("content").onclick=e=>{
 const b=e.target.closest("[data-act]");if(!b || state.busy)return;
 const id=+b.dataset.id,act=b.dataset.act;
 if(act==="play"){play();return;}
 stop();
 if(["prev","next","reset","cycle"].includes(act)){step(act==="prev"?state.index-1:act==="next"?state.index+1:act==="reset"?0:machine().readings.findIndex(r=>r.cycle===id));return;}
 task(async()=>{
  if(act==="navanalytics")return navigate("analytics");
  if(act==="openreview"){focusReview=id;return navigate("reviews");}
  if(act==="trace" || act==="case"){const rec=act==="trace"?machine().recs.find(v=>v.id===id):null;
   const cycle=rec?rec.report.case.cycle:id;state.index=machine().readings.findIndex(r=>r.cycle===cycle);
   await navigate("assistant");if(rec){state.snapshotId=rec.snapshot_id;render();}return;}
  const a=assessment();
  if(act==="evidence"){const snap=await api("/assessments/"+a.id+"/evidence?top_k=3","POST");await loadSnapshots();state.snapshotId=snap.snapshot_id;}
  if(act==="recommend"){const rec=await api(`/assessments/${a.id}/evidence/${state.snapshotId}/recommendation`,"POST");
   if(!machine().recs.some(v=>v.id===rec.id))machine().recs.push(rec);}
  render();
 },act==="recommend"?"Generating recommendation from the saved evidence…":act==="evidence"?"Retrieving evidence…":"Loading…");
};
$("content").onsubmit=e=>{
 if(e.target.dataset.management||["knowledgeSearch","publishReference"].includes(e.target.id))return;
 e.preventDefault();const form=e.target,id=+form.dataset.id;
 const submit=e.submitter;
 if(state.busy)return;submit.disabled=true;
 task(async()=>{
  if(form.id==="reviewform"){
   const rec=await api("/recommendations/"+id+"/review","PUT",{decision:submit.value,comment:$("reviewcomment").value});
   machine().recs=machine().recs.map(v=>v.id===id?rec:v);focusReview=id;
  }else if(form.id==="actionform"){
   const body={kind:$("kind").value,action:$("actiontext").value.trim()};
   const key="fd_action_"+id,prior=JSON.parse(sessionStorage.getItem(key)||"null");
   const encoded=new TextEncoder().encode(JSON.stringify(body));
   const digest=new Uint8Array(await crypto.subtle.digest("SHA-256",encoded));
   const fingerprint=Array.from(digest,b=>b.toString(16).padStart(2,"0")).join("");
   const draft=prior&&(prior.fingerprint===fingerprint||prior.body===JSON.stringify(body))
     ? {uuid:prior.uuid,fingerprint} : {uuid:crypto.randomUUID(),fingerprint};
   sessionStorage.setItem(key,JSON.stringify(draft));
   const record=await api(`/recommendations/${id}/actions/${draft.uuid}`,"PUT",body);
   if(!machine().actions.some(v=>v.id===record.id))machine().actions.push(record);
   sessionStorage.removeItem(key);
  }
  render();
 }).finally(()=>submit.disabled=false);
};
if(token)start();
