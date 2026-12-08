import { useEffect, useState } from "react";
import { Users, Mail, ShieldCheck } from "lucide-react";
import { DashboardLayout } from "@/components/DashboardLayout";
import { PageHeader } from "@/components/DashboardWidgets";
import { message } from "@/components/SecureExportDialog";
import api from "@/lib/api";
type Person={id:string;name:string;phone:string;email:string;enabled:number;incident_email:number};
const empty={name:"",phone:"",email:""};
export default function DownloadUsers(){
 const [people,setPeople]=useState<Person[]>([]);
 const [form,setForm]=useState(empty);
 const [editing,setEditing]=useState<string|null>(null);
 const [challenge,setChallenge]=useState<any>(null);
 const [otp,setOtp]=useState("");
 const [seconds,setSeconds]=useState(0);
 const [busy,setBusy]=useState(false);
 const [error,setError]=useState("");
 const [notice,setNotice]=useState("");
 const load=()=>api.get("/backups/access/recipients").then(r=>setPeople(r.data)).catch(e=>setError(message(e)));
 useEffect(()=>{load();},[]);
 useEffect(()=>{const tick=()=>setSeconds(challenge?Math.max(0,Math.ceil(challenge.expires_at-Date.now()/1000)):0);tick();const t=setInterval(tick,500);return()=>clearInterval(t);},[challenge]);
 function reset(){setEditing(null);setChallenge(null);setOtp("");setForm(empty);}
 async function run(task:()=>Promise<void>){setBusy(true);setError("");setNotice("");try{await task();}catch(e){setError(message(e));}finally{setBusy(false);}}
 function submit(){return run(async()=>{if(editing){await api.patch("/backups/access/recipients/"+editing,{name:form.name,phone:form.phone});setNotice("Recipient updated.");reset();await load();}else{const r=await api.post("/backups/access/register",form);setChallenge(r.data);setOtp("");setNotice("Verification email accepted by the email provider. Enter the recipient's code.");}});}
 function verify(){return run(async()=>{await api.post("/backups/access/register/verify",{challenge_id:challenge.challenge_id,otp});setNotice("Email verified. Recipient registered successfully.");reset();await load();});}
 return <DashboardLayout><div className="space-y-6"><PageHeader title="Users" subtitle="Manage verified recipients authorized to download confidential database archives."/>
 <div className="rounded-2xl border bg-card p-6 space-y-4"><h2 className="flex items-center gap-2 text-lg font-semibold"><Users className="h-5 w-5 text-primary"/>{editing?"Edit authorized user":"Register download user"}</h2>
 <p className="text-sm text-muted-foreground">These users are download recipients, not dashboard login accounts. Email is verified before registration and cannot be edited later.</p>
 {error&&<p role="alert" className="rounded-xl bg-destructive/10 p-3 text-destructive">{error}</p>}{notice&&<p role="status" className="rounded-xl bg-primary/10 p-3 text-primary">{notice}</p>}
 <form className="grid gap-4 md:grid-cols-3" onSubmit={e=>{e.preventDefault();submit();}}>{(["name","phone","email"] as const).map(k=><label className="text-sm font-medium" key={k}>{k==="name"?"Full name":k==="phone"?"Phone number":"Email address"}<input required className="mt-2 w-full rounded-xl border bg-background p-3" type={k==="email"?"email":k==="phone"?"tel":"text"} disabled={busy||!!challenge||(k==="email"&&!!editing)} value={form[k]} onChange={e=>setForm({...form,[k]:e.target.value})}/></label>)}<div className="md:col-span-3 flex gap-2"><button className="rounded-xl bg-primary px-4 py-2 text-primary-foreground disabled:opacity-50" disabled={busy||!!challenge}>{editing?"Save changes":"Send verification OTP"}</button><button type="button" className="rounded-xl border px-4 py-2" disabled={busy} onClick={reset}>Clear / cancel</button></div></form>
 {challenge&&<form className="rounded-2xl border bg-background/60 p-4 space-y-3" onSubmit={e=>{e.preventDefault();verify();}}><p className="flex gap-2 text-sm"><Mail className="h-4 w-4"/> Verify {form.email} · {seconds}s remaining</p><input aria-label="Verification code" inputMode="numeric" autoComplete="one-time-code" maxLength={6} className="rounded-xl border bg-background p-3 tracking-widest" value={otp} onChange={e=>setOtp(e.target.value.replace(/\D/g,""))}/><div className="flex gap-2"><button className="rounded-xl bg-primary px-4 py-2 text-primary-foreground disabled:opacity-50" disabled={busy||otp.length!==6||seconds<=0}>Verify & register</button><button type="button" disabled={busy} className="rounded-xl border px-3" onClick={submit}>Resend OTP ({challenge.remaining} remaining)</button></div></form>}</div>
 <div className="rounded-2xl border bg-card p-5 space-y-3"><h2 className="flex gap-2 font-semibold"><ShieldCheck className="h-5 w-5 text-primary"/> Authorized recipients ({people.filter(p=>p.enabled).length})</h2><div className="overflow-auto"><table className="w-full text-sm"><thead><tr>{["Name","Phone","Verified email","Access","Actions"].map(h=><th key={h} className="p-3 text-left">{h}</th>)}</tr></thead><tbody>{people.map(p=><tr key={p.id} className="border-t"><td className="p-3">{p.name}</td><td className="p-3">{p.phone}</td><td className="p-3">{p.email}</td><td className="p-3">{p.enabled?"Authorized":"Revoked"}</td><td className="p-3 whitespace-nowrap"><button disabled={busy} className="rounded-lg border px-3 py-1" onClick={()=>{setChallenge(null);setEditing(p.id);setForm({name:p.name,phone:p.phone,email:p.email});}}>Edit</button><button disabled={busy} aria-pressed={!!p.incident_email} className={"ml-2 rounded-lg border px-3 py-1 "+(p.incident_email?"bg-primary text-primary-foreground":"")} onClick={()=>run(async()=>{await api.patch("/backups/access/recipients/"+p.id+"/incident-email",{enabled:!p.incident_email});await load();})}>{p.incident_email?"Incident email ON":"Enable incident email"}</button>{!!p.enabled&&<button disabled={busy} className="ml-2 rounded-lg border px-3 py-1 text-destructive" onClick={()=>{if(window.confirm("Revoke download access for this recipient?"))run(async()=>{await api.post("/backups/access/recipients/"+p.id+"/revoke");await load();});}}>Revoke</button>}</td></tr>)}</tbody></table>{!people.length&&<p className="p-4 text-sm text-muted-foreground">No registered recipients.</p>}</div></div></div></DashboardLayout>;
}
