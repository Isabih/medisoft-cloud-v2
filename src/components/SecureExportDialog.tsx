import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { ShieldCheck, Mail, Database, Download, CheckCircle2 } from "lucide-react";
import api from "@/lib/api";
type Recipient={id:string;name:string;email:string;enabled:number};
type Challenge={challenge_id:string;expires_at:number;remaining:number};
export function message(e:any){return typeof e?.response?.data?.detail==="string"?e.response.data.detail:e?.message||"Request failed";}
export default function SecureExportDialog({center,kind="export",filename,onClose}:{center:any;kind?:"export"|"hourly"|"nightly";filename?:string;onClose:()=>void}){
 const [people,setPeople]=useState<Recipient[]>([]);
 const [person,setPerson]=useState("");
 const [challenge,setChallenge]=useState<Challenge|null>(null);
 const [otp,setOtp]=useState("");
 const [seconds,setSeconds]=useState(0);
 const [busy,setBusy]=useState(false);
 const [error,setError]=useState("");
 const [phase,setPhase]=useState<"authorize"|"export"|"ready"|"download"|"done">("authorize");
 const [progress,setProgress]=useState({stage:"Waiting for authorization",percent:0});
 const [transfer,setTransfer]=useState<number|null>(null);
 const [result,setResult]=useState<any>(null);
 const [freshness,setFreshness]=useState<any>(null);
 const [checkingFreshness,setCheckingFreshness]=useState(kind==="export");
 async function refreshFreshness(){setCheckingFreshness(true);try{const r=await api.get("/backups/export-freshness/"+center.id,{timeout:30000});setFreshness(r.data);}catch{setFreshness({status:"unknown",reason:"Unable to check latest orders. Freshness is not verified."});}finally{setCheckingFreshness(false);}}
 useEffect(()=>{if(kind==="export")refreshFreshness();},[center.id,kind]);
 useEffect(()=>{api.get("/backups/access/recipients").then(r=>setPeople(r.data.filter((p:Recipient)=>p.enabled))).catch(e=>setError(message(e)));},[]);
 useEffect(()=>{const tick=()=>setSeconds(challenge?Math.max(0,Math.ceil(challenge.expires_at-Date.now()/1000)):0);tick();const t=setInterval(tick,500);return()=>clearInterval(t);},[challenge]);
 useEffect(()=>{if(phase!=="export"||!challenge)return;let live=true;const poll=()=>api.get("/backups/access/progress/"+challenge.challenge_id).then(r=>{if(live)setProgress(r.data);}).catch(()=>{});poll();const t=setInterval(poll,1000);return()=>{live=false;clearInterval(t);};},[phase,challenge]);
 async function requestCode(){setBusy(true);setError("");setChallenge(null);setOtp("");try{const r=await api.post("/backups/access/otp",{recipient_id:person,center_id:center.id,kind});setChallenge(r.data);}catch(e){setError(message(e));}finally{setBusy(false);}}
 async function transferFile(path:string,body?:any,name?:string){
   setPhase("download");setTransfer(null);
   const config={responseType:"blob" as const,timeout:750000,onDownloadProgress:(e:any)=>setTransfer(e.total?Math.min(100,Math.floor(e.loaded/e.total*100)):null)};
   const r=body?await api.post(path,body,config):await api.get(path,config);
   const url=URL.createObjectURL(r.data);const a=document.createElement("a");a.href=url;a.download=name||center.database_name+".sql.zst";document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),60000);setTransfer(100);setPhase("done");
 }
 async function authorize(){if(!challenge||seconds<=0)return;setBusy(true);setError("");const credentials={challenge_id:challenge.challenge_id,otp};setOtp("");
  try{if(kind==="export"){setPhase("export");const r=await api.post("/backups/export",credentials,{params:{center_id:center.id},timeout:750000});setResult(r.data);setProgress({stage:"Archive ready",percent:100});setPhase("ready");}else{await transferFile("/backups/download/"+center.id+"/"+kind,credentials,filename);}}
  catch(e:any){if(e?.response?.data instanceof Blob){try{const d=JSON.parse(await e.response.data.text());setError(d.detail||"Download failed");}catch{setError("Download failed");}}else setError(message(e));setPhase("authorize");setChallenge(null);}finally{setBusy(false);}
 }
 async function download(){setBusy(true);setError("");try{await transferFile("/backups/export/"+result.export_id,undefined,result.filename);}catch(e){setError(message(e));setPhase("ready");}finally{setBusy(false);}}
 function saveManifest(){const url=URL.createObjectURL(new Blob([JSON.stringify(result.manifest,null,2)],{type:"application/json"}));const a=document.createElement("a");a.href=url;a.download=center.database_name+".manifest.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
 const bar=(n:number|null)=><div className="h-3 overflow-hidden rounded-full bg-slate-500/20"><div className={"h-full rounded-full bg-gradient-to-r from-teal-500 to-cyan-400 transition-all duration-700 "+(n===null?"w-1/3 animate-pulse":"")} style={n===null?undefined:{width:n+"%"}}/></div>;
 return createPortal(<div role="dialog" aria-modal="true" aria-label="Secure database recovery" className="glass-overlay fixed inset-0 z-50 grid place-items-center p-4"><div className="glass-dialog w-full max-w-xl max-h-[94vh] overflow-y-auto p-7 space-y-5">
 <div className="flex items-center gap-3"><div className="rounded-2xl bg-primary/10 p-3"><ShieldCheck className="h-7 w-7 text-primary"/></div><div><p className="text-xs uppercase tracking-widest text-primary">Medisoft · Secure data recovery</p><h2 className="text-xl font-bold">{center.name}</h2><p className="text-xs text-muted-foreground">{center.database_name}</p></div></div>
 {error&&<p role="alert" className="rounded-xl bg-destructive/10 p-3 text-sm text-destructive">{error}</p>}
 {phase==="authorize"&&kind==="export"&&<section aria-live="polite" className={"rounded-2xl border p-4 space-y-2 "+(freshness?.status==="green"?"border-emerald-500/40 bg-emerald-500/10":freshness?.status==="blue"?"border-blue-500/40 bg-blue-500/10":freshness?.status==="red"?"border-red-500/40 bg-red-500/10":"bg-muted/40")}>
 <div className="flex justify-between items-center gap-2"><p className="text-xs font-semibold uppercase tracking-widest">Latest cloud order</p><button className="text-xs underline disabled:opacity-50" disabled={checkingFreshness||busy} onClick={refreshFreshness}>Refresh</button></div>
 {checkingFreshness?<p className="animate-pulse text-sm">Checking live database…</p>:<><p className="text-xl font-bold tabular-nums">{freshness?.latest_order_at?new Date(freshness.latest_order_at).toLocaleString("en-GB",{timeZone:"Africa/Kigali",dateStyle:"medium",timeStyle:"medium"})+" CAT":"Unavailable"}</p><p className={"font-semibold text-sm "+(freshness?.status==="green"?"text-emerald-600 dark:text-emerald-400":freshness?.status==="blue"?"text-blue-600 dark:text-blue-400":freshness?.status==="red"?"text-red-600 dark:text-red-400":"text-muted-foreground")}>{freshness?.status==="green"?"Recent · 6 hours or less":freshness?.status==="blue"?"Aging · less than 24 hours":freshness?.status==="red"?"Stale · 24 hours or more":"Freshness unknown"}{freshness?.age_seconds>=0&&freshness?.age_seconds!=null?" · "+Math.floor(freshness.age_seconds/3600)+"h "+Math.floor(freshness.age_seconds%3600/60)+"m old":""}</p><p className="text-xs text-muted-foreground">{freshness?.reason} · Order activity is not proof of replication completeness.</p></>}
 </section>}
 {phase==="authorize"&&<div className="space-y-4"><label className="block text-sm font-semibold">Authorized recipient<select className="mt-2 w-full rounded-xl border bg-background/70 p-3" value={person} disabled={busy} onChange={e=>{setPerson(e.target.value);setChallenge(null);setOtp("");}}><option value="">Select your name</option>{people.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}</select></label>{!people.length&&<p className="text-sm text-muted-foreground">No verified recipients. Register one in Users.</p>}<button className="rounded-xl bg-primary text-primary-foreground px-4 py-2 disabled:opacity-50" disabled={!person||busy||checkingFreshness} onClick={requestCode}><Mail className="inline h-4 w-4 mr-2"/>{busy?"Please wait…":challenge?"Send another OTP":"Send email OTP"}</button>{challenge&&<form className="space-y-3" onSubmit={e=>{e.preventDefault();authorize();}}><p className="text-xs text-muted-foreground">Code expires in {seconds}s · {challenge.remaining} requests remaining today</p><input aria-label="Email OTP" className="w-full rounded-xl border bg-background p-3 text-center text-xl tracking-[0.5em]" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={otp} onChange={e=>setOtp(e.target.value.replace(/\D/g,""))}/><button className="w-full rounded-xl bg-primary text-primary-foreground p-3 disabled:opacity-50" disabled={busy||seconds<=0||otp.length!==6}>Verify and {kind==="export"?"export":"download"}</button></form>}</div>}
 {phase==="export"&&<div className="space-y-3"><Database className="h-9 w-9 text-primary animate-pulse"/><div className="flex justify-between text-sm"><span>{progress.stage}</span><b>{progress.percent}%</b></div>{bar(progress.percent)}<p className="text-xs text-muted-foreground">Percentage reflects completed verification stages, not estimated database bytes.</p></div>}
 {(phase==="ready"||phase==="done")&&result&&<div className="space-y-3"><p className="flex gap-2 text-sm font-semibold text-primary"><CheckCircle2 className="h-5 w-5"/> Archive integrity verified</p><p className="text-sm">Restore verification: not tested · Replica freshness: not verified</p><p className="text-xs break-all">SHA-256: {result.manifest.sha256}</p><p className="text-xs">Completion email: {result.email_status==="sent"?"accepted by provider":"not accepted"}</p><button className="rounded-xl border px-3 py-2 text-sm" onClick={saveManifest}>Save verification manifest</button>{phase==="ready"&&<button className="ml-2 rounded-xl bg-primary px-4 py-2 text-primary-foreground" disabled={busy} onClick={download}><Download className="inline h-4 w-4 mr-2"/>Download archive</button>}</div>}
 {phase==="download"&&<div className="space-y-3"><div className="flex justify-between text-sm"><span>Receiving database archive</span><b>{transfer===null?"Transferring…":transfer+"%"}</b></div>{bar(transfer)}</div>}
 {phase==="done"&&<p className="text-sm text-primary">Transfer complete. Your browser has been asked to save the file. Confirm it exists on your computer. {kind==="export"?"The server removes the temporary export after sending the response.":""}</p>}
 <button className="rounded-xl border px-4 py-2 text-sm disabled:opacity-50" disabled={busy} onClick={onClose}>{phase==="done"?"Close":"Cancel / close"}</button>
 </div></div>, document.body);
}
