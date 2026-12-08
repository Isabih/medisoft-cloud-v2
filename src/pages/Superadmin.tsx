import {useEffect,useState} from "react";
import {DashboardLayout} from "@/components/DashboardLayout";
import {PageHeader} from "@/components/DashboardWidgets";
import {Button} from "@/components/ui/button";
import {Input} from "@/components/ui/input";
import {ShieldCheck,Users,KeyRound} from "lucide-react";
import api from "@/lib/api";
import SuperadminAccount from "@/components/SuperadminAccount";
type Admin={id:string;username:string;email:string;role:string;download_access:boolean};
type Action="create"|"edit"|"reset"|"access"|"download";
export default function Superadmin(){
 const [rows,setRows]=useState<Admin[]>([]);
 const [action,setAction]=useState<Action>("create");
 const [selected,setSelected]=useState<Admin|null>(null);
 const [username,setUsername]=useState("");
 const [email,setEmail]=useState("");
 const [password,setPassword]=useState("");
 const [current,setCurrent]=useState("");
 const [reason,setReason]=useState("");
 const [busy,setBusy]=useState(false);
 const [error,setError]=useState("");
 const [notice,setNotice]=useState("");
 const load=async()=>{try{setRows((await api.get("/superadmin/admins")).data);}catch(e:any){setError(e?.response?.data?.detail||"Unable to load administrators");}};
 useEffect(()=>{void load();},[]);
 function choose(a:Action,r:Admin|null){setAction(a);setSelected(r);setUsername(r?.username||"");setEmail(r?.email||"");setPassword("");setCurrent("");setReason("");setError("");setNotice("");}
 async function submit(e:React.FormEvent){e.preventDefault();setBusy(true);setError("");setNotice("");try{
 const body={current_password:current,reason};
 const path="/superadmin/admins"+(selected?"/"+selected.id:"");
 if(action==="create")await api.post(path,{...body,username,email,password});
 else if(action==="edit")await api.patch(path,{...body,username,email});
 else if(action==="reset")await api.post(path+"/reset",{...body,password});
 else if(action==="access")await api.post(path+"/access",{...body,enabled:selected?.role==="admin_disabled"});
 else await api.post(path+"/download",{...body,enabled:!selected?.download_access});
 choose("create",null);setNotice(action==="access"&&selected?.role==="admin_disabled"?"Administrator enabled. Reset their password before they can sign in.":"Security change saved.");await load();
 }catch(e:any){setError(typeof e?.response?.data?.detail==="string"?e.response.data.detail:"Security change failed");}finally{setCurrent("");setPassword("");setBusy(false);}}
 return <DashboardLayout><PageHeader title="Super Administrator" subtitle="Medisoft V4.2 · Security and access management"/>
 <SuperadminAccount />
 <div className="grid md:grid-cols-3 gap-4 mb-6">{[["Administrators",rows.length],["Active",rows.filter(r=>r.role==="admin").length],["Download grants",rows.filter(r=>r.download_access).length]].map(([label,value])=><div key={label} className="glass-panel rounded-2xl border p-5"><ShieldCheck className="text-primary mb-2"/><p className="text-sm text-muted-foreground">{label}</p><p className="text-2xl font-bold">{value}</p></div>)}</div>
 <section className="glass-panel rounded-2xl border p-5 space-y-4"><h2 className="font-semibold flex gap-2"><Users className="text-primary"/>Administrator accounts</h2><Button variant="outline" onClick={()=>choose("create",null)}>New administrator</Button>
 <div className="overflow-auto"><table className="w-full text-sm"><thead><tr>{["Username","Email","Status","Download access","Actions"].map(h=><th key={h} className="text-left p-3">{h}</th>)}</tr></thead><tbody>{rows.map(r=><tr key={r.id} className="border-t"><td className="p-3">{r.username}</td><td className="p-3">{r.email||"Not set"}</td><td className="p-3">{r.role==="admin_pending"?"Password change required":r.role==="admin_disabled"?"Disabled":"Active"}</td><td className="p-3">{r.download_access?"Granted":"Denied"}</td><td className="p-3 flex flex-wrap gap-2">{(["edit","reset","access","download"] as Action[]).map(a=><Button key={a} variant="outline" size="sm" disabled={busy} onClick={()=>choose(a,r)}>{a==="edit"?"Edit":a==="reset"?"Reset password":a==="access"?r.role==="admin_disabled"?"Enable":"Disable":r.download_access?"Revoke downloads":"Grant downloads"}</Button>)}</td></tr>)}</tbody></table></div></section>
 <form className="glass-panel rounded-2xl border p-5 mt-5 space-y-4" onSubmit={submit}><h2 className="font-semibold flex gap-2"><KeyRound className="text-primary"/>{action==="create"?"Create administrator":action+" · "+selected?.username}</h2>
 {["create","edit"].includes(action)&&<div className="grid sm:grid-cols-2 gap-3"><label>Username<Input required value={username} onChange={e=>setUsername(e.target.value)}/></label><label>Email<Input required type="email" value={email} onChange={e=>setEmail(e.target.value)}/></label></div>}
 {["create","reset"].includes(action)&&<label className="block">Temporary password<Input required type="password" autoComplete="new-password" minLength={14} value={password} onChange={e=>setPassword(e.target.value)}/><p className="text-xs text-muted-foreground">Share securely. Mandatory change on first login.</p></label>}
 <label className="block">Reason for this action<Input required minLength={5} maxLength={500} value={reason} onChange={e=>setReason(e.target.value)}/></label>
 <label className="block">Current Superadmin password<Input required type="password" autoComplete="current-password" value={current} onChange={e=>setCurrent(e.target.value)}/></label>
 {error&&<p role="alert" className="text-destructive">{error}</p>}{notice&&<p role="status" className="text-primary">{notice}</p>}
 <Button disabled={busy} type="submit">{busy?"Saving…":"Confirm security action"}</Button></form></DashboardLayout>;
}
