"use strict";
const $ = id => document.getElementById(id);
let token="", me=null, current=null;
const labels={duplicate_ledger:"Duplicate ledger records",duplicate_provider:"Duplicate provider records",amount_mismatch:"Amount mismatch",status_mismatch:"Status mismatch",missing_provider:"Provider record overdue",missing_ledger:"Ledger record overdue",unapproved_adjustment:"Unapproved adjustment",repeat_complaints:"Repeated complaints",amount_anomaly:"Amount anomaly"};
const elem=(tag,text,css)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(css)n.className=css;return n};
const set=(id,text)=>$(id).textContent=text;
// Public demo only: browser-local fixture, never authenticates or calls a payment API.
let fixture=null, demo=null;
async function ensureDemo(){
 if(!fixture){const r=await fetch("./assets/fixture.json");if(!r.ok)throw Error("Demo fixture could not load");fixture=await r.json();}
 if(!demo){try{demo=JSON.parse(sessionStorage.getItem("sentinel-demo-v2"))||structuredClone(fixture)}catch{demo=structuredClone(fixture)}}
}
function persist(){try{sessionStorage.setItem("sentinel-demo-v2",JSON.stringify(demo))}catch{}}
function respond(value){return new Response(JSON.stringify(value),{headers:{"Content-Type":"application/json"}})}
async function api(path,method="GET",payload){
 await ensureDemo();
 const url=new URL(path,location.origin),p=url.pathname;
 if(p==="/api/me"){if(!["analyst","reviewer","auditor","ingest"].includes(token))throw Error("Select a demo role");return respond({name:"Demo "+token,role:token,demo:true})}
 if(p==="/api/overview"){
  if(token==="ingest")throw Error("This role cannot view investigations");
  const q=url.searchParams.get("search")?.toLowerCase()||"", status=url.searchParams.get("status");
  const cases=demo.cases.filter(c=>(!status||c.status===status)&&(!q||[c.id,c.provider,c.reference].some(v=>v.toLowerCase().includes(q))));
  const active=demo.cases.filter(c=>c.status!=="closed"), counts={};active.forEach(c=>counts[c.rule]=(counts[c.rule]||0)+1);
  return respond({summary:{...demo.summary,open_cases:active.length,review_cases:active.filter(c=>c.status==="review").length,high_cases:active.filter(c=>c.severity==="high").length},cases,by_rule:Object.entries(counts).map(([rule,count])=>({rule,count})).sort((a,b)=>b.count-a.count),by_source:demo.by_source})
 }
 if(p==="/api/pipeline"){if(!["ingest","auditor"].includes(token))throw Error("Ingest or auditor role required");return respond(demo.pipeline)}
 if(p==="/api/audit"){if(token!=="auditor")throw Error("Auditor role required");return respond(demo.audit)}
 if(p==="/api/export"){const columns=["id","title","provider","reference","severity","status","owner","updated_at"];const csv=[columns.join(","),...demo.cases.map(c=>columns.map(k=>'"'+String(c[k]??"").replaceAll('"','""')+'"').join(","))].join("\n");return new Response(csv,{headers:{"Content-Type":"text/csv"}})}
 const matched=p.match(/^\/api\/cases\/([^/]+)(\/action)?$/);
 if(matched){if(token==="ingest")throw Error("Not allowed");const d=demo.details[matched[1]];if(!d)throw Error("Case not found");const c=demo.cases.find(x=>x.id===matched[1]);d.case={...c};
  if(!matched[2])return respond(d);
  if(method!=="POST"||c.revision!==payload.revision)throw Error("Case changed; reopen it");
  const note=String(payload.note||"").trim();if(note.length<5||note.length>1000)throw Error("Enter a 5–1000 character note");
  const action=payload.action;
  if(action==="claim"&&token==="analyst"&&c.status==="open"){c.status="investigating";c.owner=me.name}
  else if(action==="submit"&&token==="analyst"&&c.status==="investigating"&&c.owner===me.name)c.status="review";
  else if(token==="reviewer"&&c.status==="review"&&c.owner!==me.name&&["return","close"].includes(action))c.status=action==="close"?"closed":"investigating";
  else throw Error("Action not allowed for the selected demo role");
  c.revision++;c.updated_at=new Date().toISOString();const entry={at:c.updated_at,actor:me.name,action,case_id:c.id,details:{note,status:c.status}};d.history.push(entry);demo.audit.unshift({...entry,details:JSON.stringify(entry.details)});d.case={...c};persist();return respond({id:c.id,status:c.status,revision:c.revision});
 }
 throw Error("This function is available in the local backend only");
}
async function json(path,method,payload){return(await api(path,method,payload)).json()}
function report(err){set("notice",err.message||String(err))}
function nav(view){
 for(const v of ["overview","ingestion","audit"])$(v).hidden=v!==view;
 for(const [id,v] of [["navOverview","overview"],["navIngest","ingestion"],["navAudit","audit"]])$(id).classList.toggle("active",v===view);
}
function addMetric(label,value,risk){const n=elem("div",undefined,"metric"+(risk?" risk":""));n.append(elem("span",label),elem("strong",Number(value).toLocaleString()));$("metrics").append(n)}
function renderBars(id,rows,key){
 const host=$(id);host.replaceChildren();host.className="bars";const max=Math.max(1,...rows.map(r=>r.count));
 if(!rows.length){host.append(elem("p","No data yet."));return}
 for(const r of rows){const name=labels[r[key]]||r[key],row=elem("div",undefined,"bar-row"),bar=elem("progress");bar.max=max;bar.value=r.count;bar.setAttribute("aria-label",name);row.append(elem("span",name),bar,elem("span",r.count));host.append(row);}
}
async function load(){
 try{set("notice","");const q=new URLSearchParams();if($("filter").value)q.set("status",$("filter").value);if($("search").value)q.set("search",$("search").value);const data=await json("/api/overview?"+q);$("metrics").replaceChildren();
 const s=data.summary;addMetric("Events ingested",s.events);addMetric("Open investigations",s.open_cases);addMetric("High-risk open",s.high_cases,true);addMetric("Awaiting review",s.review_cases);
 const recon=$("recon");recon.replaceChildren(elem("h2","Reconciliation coverage"));
 const rc=s.reconciliation_groups;const matched=rc?((s.matched_groups/rc)*100).toFixed(1)+"%":"N/A";
 recon.append(elem("strong",matched+" exact matches"),elem("p",s.matched_groups+" of "+rc+" transaction reference groups match amount and status with exactly one record on each side; "+s.unmatched_groups+" missing one side and "+s.ambiguous_groups+" have duplicate records. Missing and ambiguous may overlap."));
 renderBars("rules",data.by_rule,"rule");renderBars("sources",data.by_source,"source");
 $("cases").replaceChildren();for(const c of data.cases){const tr=elem("tr");let name=elem("td");name.append(elem("strong",c.title),elem("small",c.id+(c.observed?"":" · signal cleared")));tr.append(name,elem("td",c.provider+" / "+c.reference));for(const v of [c.severity,c.status]){const d=elem("td");d.append(elem("span",v,"badge "+v));tr.append(d)}tr.append(elem("td",c.owner||"Unassigned"));const td=elem("td");const b=elem("button","Open");b.onclick=()=>openCase(c.id);td.append(b);tr.append(td);$("cases").append(tr)}
 set("caseLimit",data.cases.length+" cases shown (maximum 200; summary totals include all cases).");
 }catch(e){report(e)}
}
async function openCase(cid){try{const d=await json("/api/cases/"+encodeURIComponent(cid));current=d.case;set("detailTitle",current.title);const host=$("detailBody");host.replaceChildren();
 host.append(elem("p",current.id+" · "+current.provider+" / "+current.reference+" · "+current.status+" · "+(current.observed?"Signal active":"Signal cleared; human disposition required")));
 host.append(elem("h3","Related source events (UTC)"));const t=elem("table"),head=elem("tr");for(const x of ["Source / event","Status","Amount (KES)","Timestamp"])head.append(elem("th",x));t.append(head);
 for(const e of d.events){const tr=elem("tr");for(const x of [e.source+" / "+e.event_id,e.status,(e.amount_minor/100).toLocaleString("en-KE",{minimumFractionDigits:2,maximumFractionDigits:2}),e.timestamp])tr.append(elem("td",x));t.append(tr)}
 const wrap=elem("div",undefined,"table-wrap");wrap.append(t);host.append(wrap,elem("h3","Evidence event IDs"),elem("pre",current.evidence.join("\n")),elem("h3","Decision history"));
 for(const h of d.history)host.append(elem("p",h.at+" · "+h.actor+" · "+h.action+(h.details.note?" — "+h.details.note:"")));
 let actions=[];if(me.role==="analyst"&&current.status==="open")actions=["claim"];if(me.role==="analyst"&&current.status==="investigating"&&current.owner===me.name)actions=["submit"];if(me.role==="reviewer"&&current.status==="review"&&current.owner!==me.name)actions=["close","return"];
 $("actionForm").hidden=!actions.length;$("action").replaceChildren();for(const a of actions){const x=elem("option",({claim:"Claim investigation",submit:"Submit for review",close:"Close after review",return:"Return to analyst"})[a]);x.value=a;$("action").append(x)}
 $("note").value="";set("detailError","");if(!$("detail").open)$("detail").showModal();
 }catch(e){report(e)}}
$("actionForm").onsubmit=async e=>{e.preventDefault();try{await json("/api/cases/"+current.id+"/action","POST",{action:$("action").value,note:$("note").value,revision:current.revision});await load();await openCase(current.id)}catch(err){set("detailError",err.message)}};
$("closeDetail").onclick=()=>$("detail").close();
async function demoPipeline(){const d=await json("/api/pipeline"),host=$("demoPipelineMetrics"),body=$("demoPipelineRows");host.replaceChildren();body.replaceChildren();for(const [k,label] of [["attempts","Recorded runs"],["accepted","Accepted"],["rejected","Rejected"],["replays","Replay events"]]){const n=elem("div",undefined,"metric");n.append(elem("span",label),elem("strong",Number(d.metrics[k]).toLocaleString()));host.append(n)}for(const r of d.attempts){const tr=elem("tr");for(const x of [r.id,r.kind,r.status,r.input_count,r.inserted,r.replays,r.new_cases,r.error_code||"—"])tr.append(elem("td",x));body.append(tr)}}
async function audit(){try{const rows=await json("/api/audit");$("auditRows").replaceChildren();for(const r of rows){const tr=elem("tr");for(const x of [r.at,r.actor,r.action,r.case_id||"—",r.details])tr.append(elem("td",x));tr.lastChild.className="wrap";$("auditRows").append(tr)}}catch(e){report(e)}}
$("loginForm").onsubmit=async e=>{e.preventDefault();token=$("token").value.trim();try{me=await json("/api/me");$("login").hidden=true;$("workspace").hidden=false;$("signOut").hidden=false;$("reset").hidden=false;set("identity",me.name+" · "+me.role);$("navOverview").hidden=me.role==="ingest";$("navIngest").hidden=me.role!=="ingest";$("navAudit").hidden=me.role!=="auditor";nav(me.role==="ingest"?"ingestion":"overview");if(me.role!=="ingest")await load();else{const host=$("ingestSummary");host.replaceChildren();for(const [label,value] of [["Events",demo.summary.events],["Sources",demo.summary.sources],["References",demo.summary.reconciliation_groups],["Matched",demo.summary.matched_groups]]){const n=elem("div",undefined,"metric");n.append(elem("span",label),elem("strong",value));host.append(n)}renderBars("ingestSources",demo.by_source,"source");await demoPipeline()}}catch(err){token="";set("authError",err.message)}};
$("signOut").onclick=()=>location.reload();$("reset").onclick=()=>{if(confirm("Reset all fictional case decisions?")){sessionStorage.removeItem("sentinel-demo-v2");location.reload()}};
$("navOverview").onclick=()=>{if(me&&me.role!=="ingest"){nav("overview");load()}};
$("navIngest").onclick=()=>{nav("ingestion");demoPipeline().catch(report)};
$("navAudit").onclick=()=>{nav("audit");audit()};
$("reloadAudit").onclick=audit;$("refresh").onclick=load;$("filter").onchange=load;$("search").onchange=load;
$("export").onclick=async()=>{try{const r=await api("/api/export"),url=URL.createObjectURL(await r.blob()),a=elem("a");a.href=url;a.download="sentinel-case-snapshot.csv";a.click();URL.revokeObjectURL(url)}catch(e){report(e)}};
