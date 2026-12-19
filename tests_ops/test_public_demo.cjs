/* Isolated client-side workflow smoke; simulated DOM and fixture, no real auth. */
const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const fixture=JSON.parse(fs.readFileSync("demo_site/assets/fixture.json","utf8"));
const elements=new Map(), store=new Map();
const context=vm.createContext({
  Response,URL,URLSearchParams,structuredClone,console,
  document:{getElementById:id=>{if(!elements.has(id))elements.set(id,{});return elements.get(id)}},
  location:{origin:"http://localhost:8090",reload:()=>{}},
  sessionStorage:{getItem:k=>store.get(k)||null,setItem:(k,v)=>store.set(k,v),removeItem:k=>store.delete(k)},
  fetch:async p=>{assert.equal(p,"./assets/fixture.json");return new Response(JSON.stringify(fixture))}
});
vm.runInContext(fs.readFileSync("demo_site/assets/app.js","utf8"),context);
const call=(script)=>vm.runInContext(script,context);
(async()=>{
  await call('token="analyst"; me={name:"Demo analyst",role:"analyst"}; ensureDemo()');
  const data=await call('json("/api/overview")');
  assert.equal(data.summary.events,263);assert.equal(data.cases.length,62);
  context.cid=data.cases[0].id;
  const rev=data.cases[0].revision;context.rev=rev;
  await call('json("/api/cases/"+cid+"/action","POST",{action:"claim",note:"Claimed for test",revision:rev})');
  await call('json("/api/cases/"+cid+"/action","POST",{action:"submit",note:"Evidence reviewed",revision:rev+1})');
  await assert.rejects(call('json("/api/cases/"+cid+"/action","POST",{action:"close",note:"Invalid analyst closure",revision:rev+2})'),/not allowed/);
  await call('token="reviewer"; me={name:"Demo reviewer",role:"reviewer"}; json("/api/cases/"+cid+"/action","POST",{action:"close",note:"Independent review complete",revision:rev+2})');
  const detail=await call('json("/api/cases/"+cid)');
  assert.equal(detail.case.status,"closed");
  const after=await call('json("/api/overview")');assert.equal(after.summary.open_cases,61);
  await call('token="auditor"; me={name:"Demo auditor",role:"auditor"}');
  const audit=await call('json("/api/audit")');assert.equal(audit[0].action,"close");
  assert.ok(store.get("sentinel-demo-v2"));
  const runs=await call('json("/api/pipeline")');
  assert.equal(runs.metrics.attempts,4);
  assert.equal(runs.metrics.rejected,1);
  assert.equal(runs.metrics.replays,263);
  console.log("Public demo workflow smoke passed (simulated DOM)");
})().catch(e=>{console.error(e);process.exitCode=1});
