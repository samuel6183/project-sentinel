"use strict";
const $ = id => document.getElementById(id);
let token="", me=null, current=null;
const labels={duplicate_ledger:"Duplicate ledger records",duplicate_provider:"Duplicate provider records",amount_mismatch:"Amount mismatch",status_mismatch:"Status mismatch",missing_provider:"Provider record overdue",missing_ledger:"Ledger record overdue",unapproved_adjustment:"Unapproved adjustment",repeat_complaints:"Repeated complaints",amount_anomaly:"Amount anomaly"};
const elem=(tag,text,css)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(css)n.className=css;return n};
const set=(id,text)=>$(id).textContent=text;
async function api(path,method="GET",payload){
 const opts={method,headers:{Authorization:"Bearer "+token}};
 if(payload!==undefined){opts.headers["Content-Type"]="application/json";opts.body=JSON.stringify(payload);}
 const r=await fetch(path,opts);
 if(!r.ok){let detail="Request failed ("+r.status+")";try{const j=await r.json();if(typeof j.detail==="string")detail=j.detail}catch{}throw Error(detail)}
 return r;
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
async function pipeline(prefix="pipeline"){try{const d=await json("/api/pipeline");const host=$(prefix+"Metrics"),body=$(prefix+"Rows");host.replaceChildren();body.replaceChildren();for(const [k,label] of [["attempts","Recorded runs"],["accepted","Accepted"],["rejected","Rejected"],["replays","Replay events"]]){const n=elem("div",undefined,"metric");n.append(elem("span",label),elem("strong",Number(d.metrics[k]).toLocaleString()));host.append(n)}for(const r of d.attempts){const tr=elem("tr");for(const x of [r.id,r.kind,r.status,r.input_count,r.inserted,r.replays,r.new_cases,r.error_code||"—",r.finished_at])tr.append(elem("td",x));body.append(tr)}}catch(e){report(e)}}
async function audit(){try{const rows=await json("/api/audit");$("auditRows").replaceChildren();for(const r of rows){const tr=elem("tr");for(const x of [r.at,r.actor,r.action,r.case_id||"—",r.details])tr.append(elem("td",x));tr.lastChild.className="wrap";$("auditRows").append(tr)}}catch(e){report(e)}}
$("loginForm").onsubmit=async e=>{e.preventDefault();token=$("token").value.trim();try{me=await json("/api/me");$("token").value="";$("login").hidden=true;$("workspace").hidden=false;$("signOut").hidden=false;set("identity",me.name+" · "+me.role);$("navOverview").hidden=me.role==="ingest";$("navIngest").hidden=me.role!=="ingest";$("navAudit").hidden=me.role!=="auditor";$("seedDemo").hidden=!me.demo;nav(me.role==="ingest"?"ingestion":"overview");if(me.role!=="ingest")await load();else await pipeline()}catch(err){token="";set("authError",err.message)}};
$("signOut").onclick=()=>location.reload();
$("navOverview").onclick=()=>{if(me&&me.role!=="ingest"){nav("overview");load()}};
$("navIngest").onclick=()=>{nav("ingestion");pipeline()};$("reloadPipeline").onclick=()=>pipeline();
$("navAudit").onclick=()=>{nav("audit");audit();pipeline("auditPipeline")};
$("reloadAudit").onclick=()=>{audit();pipeline("auditPipeline")};$("refresh").onclick=load;$("filter").onchange=load;$("search").onchange=load;
$("export").onclick=async()=>{try{const r=await api("/api/export"),url=URL.createObjectURL(await r.blob()),a=elem("a");a.href=url;a.download="sentinel-case-snapshot.csv";a.click();URL.revokeObjectURL(url)}catch(e){report(e)}};
async function send(path,payload){try{set("ingestResult",JSON.stringify(await json(path,"POST",payload),null,2))}catch(e){set("ingestResult",e.message)}finally{await pipeline()}}
$("submitEvents").onclick=()=>{try{send("/api/events",JSON.parse($("payload").value))}catch(e){set("ingestResult","Invalid JSON: "+e.message)}};
$("seedDemo").onclick=()=>send("/api/demo");$("sweep").onclick=()=>send("/api/sweep");
