"use strict";
const roleNames = {admin:"Admin", engineer:"Maintenance Engineer", operator:"Operator"};
const statuses = ["unknown","operational","under_maintenance","offline"];
const isAdmin = () => state.identity?.role === "admin";
const canMaintain = () => ["admin","engineer"].includes(state.identity?.role);
function allowedPage(key) {
 if (key === "users") return isAdmin();
 return canMaintain() || ["overview","monitor","analytics","machines"].includes(key);
}
async function loadManagement() {
 if(state.page==="knowledge")state.documents=await api("/knowledge/documents");
 if (state.page === "users") state.users = await api("/auth/users");
 if (state.page === "machines") {
  const query = new URLSearchParams(state.filters || {});
  state.directory = await api("/machines?" + query);
 }
}
function selectOptions(values, selected) {
 return Object.entries(values).map(([key,label])=>option(key,label,key===String(selected))).join("");
}
function field(label,name,value="",required=false) {
 return `<label>${esc(label)}<input name="${name}" maxlength="120" value="${esc(value)}" ${required?"required":""}></label>`;
}
function selectField(label,name,values,value) {
 return `<label>${esc(label)}<select name="${name}">${selectOptions(values,value)}</select></label>`;
}
function renderManagement() {
 const statusChoices=Object.fromEntries(statuses.map(x=>[x,x.replaceAll("_"," ")]));
 const activeChoices={true:"Active",false:"Inactive"};
 let html;
 if (state.page === "machines") {
  const f=state.filters || {};
  const filter=field("Search code, name, type or location","q",f.q)+field("Exact type","machine_type",f.machine_type)+field("Exact location","location",f.location)+selectField("Status","operational_status",{"":"All statuses",...statusChoices},f.operational_status||"")+selectField("Registration","active",{"":"All registrations",...activeChoices},f.active||"");
  html=panel("Find machines",`<form data-management="filter">${filter}<button>Apply filters</button></form>`);
  html+=panel("Machine directory",table(["Code","Name","Type","Location","Status","Registration"],(state.directory||[]).map(m=>[esc(m.code),esc(m.name),esc(m.machine_type),esc(m.location),esc(statusChoices[m.operational_status]),m.active?"Active":"Inactive"])));
  if(isAdmin()) for(const m of state.directory||[]) {
   html+=panel(m.code,`<details><summary>Edit machine</summary><form data-management="machine" data-id="${m.id}">${field("Name","name",m.name,true)}${field("Type","machine_type",m.machine_type,true)}${field("Location","location",m.location,true)}${selectField("Operational status","operational_status",statusChoices,m.operational_status)}${selectField("Registration","active",activeChoices,m.active)}<button>Save machine</button></form></details>`);
  }
 } else {
  html=panel("Create user",`<form data-management="create"><label>Username<input required name="username" maxlength="64" autocomplete="off"></label><label>Initial password<input type="password" required minlength="16" maxlength="256" name="password" autocomplete="new-password"></label>${selectField("Role","role",roleNames,"operator")}<button>Create user</button></form>`);
  for(const u of state.users||[]) {
   const editor=u.id===state.identity.id?empty("Your account"): `<form data-management="user" data-id="${u.id}">${selectField("Role","role",roleNames,u.role)}${selectField("Access","active",activeChoices,u.active)}<button>Save access</button></form>`;
   html+=panel(u.username,empty(roleNames[u.role]+" · "+activeChoices[u.active])+editor);
  }
 }
 $("content").innerHTML=html;
}
document.addEventListener("submit",event=>{
 const form=event.target.closest("form[data-management]");
 if(!form)return;
 event.preventDefault();
 const values=Object.fromEntries(new FormData(form));
 task(async()=>{
  switch(form.dataset.management) {
   case "filter": state.filters=Object.fromEntries(Object.entries(values).filter(([,v])=>v!==""));break;
   case "create": await api("/auth/users","POST",values);break;
   case "user": await api("/auth/users/"+form.dataset.id,"PATCH",{...values,active:values.active==="true"});break;
   case "machine": await api("/machines/"+form.dataset.id,"PATCH",{...values,active:values.active==="true"});await loadFleet();return;
  }
  await loadManagement();render();
 });
});
