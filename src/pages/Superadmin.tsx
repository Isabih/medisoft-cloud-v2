import {useEffect,useState} from "react";
import {DashboardLayout} from "@/components/DashboardLayout";
import {PageHeader} from "@/components/DashboardWidgets";
import {Button} from "@/components/ui/button";
import {Input} from "@/components/ui/input";
import {Dialog,DialogContent,DialogTitle,DialogDescription,DialogHeader,DialogFooter} from "@/components/ui/dialog";
import {Badge} from "@/components/ui/badge";
import {ShieldCheck,Users,KeyRound,UserPlus,RefreshCw,Search,Pencil,LockKeyhole,Download,UserCheck,UserX,Eye,EyeOff} from "lucide-react";
import api from "@/lib/api";
import SuperadminAccount from "@/components/SuperadminAccount";
type Admin={id:string;username:string;email:string;role:string;download_access:boolean};
type Action="create"|"edit"|"reset"|"access"|"download";
export default function Superadmin(){
 const [rows,setRows]=useState<Admin[]>([]);
 const [action,setAction]=useState<Action|null>(null);
 const [selected,setSelected]=useState<Admin|null>(null);
 const [username,setUsername]=useState("");
 const [email,setEmail]=useState("");
 const [password,setPassword]=useState("");
 const [repeat,setRepeat]=useState("");
 const [show,setShow]=useState(false);
 const [current,setCurrent]=useState("");
 const [reason,setReason]=useState("");
 const [search,setSearch]=useState("");
 const [busy,setBusy]=useState(false);
 const [loading,setLoading]=useState(true);
 const [loadError,setLoadError]=useState("");
 const [error,setError]=useState("");
 const [notice,setNotice]=useState("");
 const load=async()=>{setLoading(true);setLoadError("");try{setRows((await api.get("/superadmin/admins")).data);}catch(e:any){setLoadError(typeof e?.response?.data?.detail==="string"?e.response.data.detail:"Unable to load administrators");}finally{setLoading(false);}};
 useEffect(()=>{void load();},[]);
 function choose(a:Action|null,r:Admin|null){setAction(a);setSelected(r);setUsername(r?.username||"");setEmail(r?.email||"");setPassword("");setRepeat("");setShow(false);setCurrent("");setReason("");setError("");}
 const title=action==="create"?"Create administrator":action==="edit"?"Edit administrator":action==="reset"?"Reset administrator password":action==="access"?(selected?.role==="admin_disabled"?"Enable administrator":"Disable administrator"):(selected?.download_access?"Revoke download permission":"Grant download permission");
 const description=action==="create"?"Create a monitoring account. The administrator must change the temporary password at first login.":action==="edit"?"Update the selected administrator's username and email.":action==="reset"?"Set a temporary password. Existing sessions are invalidated and a password change is required.":action==="access"?(selected?.role==="admin_disabled"?"Enable this account, then reset its password before it can sign in.":"Disable login and revoke database download access."):(selected?.download_access?"Block subsequent confidential database download requests.":"Allow confidential database downloads, subject to the existing recipient email OTP.");
 async function submit(e:React.FormEvent){e.preventDefault();if(!action||(!selected&&action!=="create"))return;setError("");setNotice("");
 if((action==="create"||action==="reset")&&password!==repeat){setError("Temporary passwords do not match.");return;}
 if(action==="create"&&(password.length<8||!/[A-Z]/.test(password)||!/[0-9]/.test(password)||new TextEncoder().encode(password).length>72)){setError("Temporary password requires at least 8 characters, one uppercase letter and one number; maximum 72 UTF-8 bytes.");return;}
 setBusy(true);try{
 const body={current_password:current,reason};
 const path="/superadmin/admins"+(selected?"/"+selected.id:"");
 if(action==="create")await api.post(path,{...body,username,email,password});
 else if(action==="edit")await api.patch(path,{...body,username,email});
 else if(action==="reset")await api.post(path+"/reset",{...body,password});
 else if(action==="access")await api.post(path+"/access",{...body,enabled:selected?.role==="admin_disabled"});
 else await api.post(path+"/download",{...body,enabled:!selected?.download_access});
 setNotice(action==="access"&&selected?.role==="admin_disabled"?"Administrator enabled. Reset their password before they can sign in.":title+": saved successfully.");choose(null,null);await load();
 }catch(e:any){setError(typeof e?.response?.data?.detail==="string"?e.response.data.detail:"Security change failed");}finally{setCurrent("");setPassword("");setRepeat("");setBusy(false);}}
 const filtered=rows.filter(r=>(r.username+" "+(r.email||"")).toLowerCase().includes(search.trim().toLowerCase()));
 return <DashboardLayout><PageHeader title="Super Administrator" subtitle="Medisoft V4.2 · Security and access management"/>
 <SuperadminAccount />
 <div className="grid md:grid-cols-3 gap-4 mb-6">{[["Administrators",rows.length],["Active accounts",rows.filter(r=>r.role==="admin").length],["Download grants",rows.filter(r=>r.download_access).length]].map(([label,value])=><div key={label} className="glass-panel rounded-2xl border p-4 flex items-center gap-4"><div className="bg-primary/10 rounded-xl p-3"><ShieldCheck className="text-primary"/></div><div><p className="text-sm text-muted-foreground">{label}</p><p className="text-2xl font-bold">{loading||loadError?"—":value}</p></div></div>)}</div>
 <section className="glass-panel rounded-2xl border p-5 space-y-4">
 <div className="flex flex-wrap items-center justify-between gap-3"><div><h2 className="font-semibold text-lg flex items-center gap-2"><Users className="text-primary h-5 w-5"/>Administrator accounts</h2><p className="text-sm text-muted-foreground">Manage monitoring accounts and permissions.</p></div><Button onClick={()=>choose("create",null)}><UserPlus className="h-4 w-4 mr-2"/>New administrator</Button></div>
 {notice&&<p role="status" className="rounded-lg bg-primary/10 p-3 text-sm text-primary">{notice}</p>}
 <div className="flex gap-2"><div className="relative flex-1 max-w-sm"><Search className="absolute left-3 top-3 h-4 w-4 text-muted-foreground"/><Input className="pl-9" aria-label="Search administrators" placeholder="Search username or email" value={search} onChange={e=>setSearch(e.target.value)}/></div><Button variant="outline" disabled={loading} onClick={load}><RefreshCw className={"mr-2 h-4 w-4 "+(loading?"animate-spin":"")}/>Refresh</Button></div>
 {loading?<p role="status" className="py-8 text-center text-muted-foreground">Loading administrators…</p>:loadError?<p role="alert" className="rounded-lg border border-destructive/30 p-4 text-destructive">{loadError}</p>:!filtered.length?<div className="rounded-xl border border-dashed py-10 text-center space-y-3"><Users className="mx-auto h-9 w-9 text-muted-foreground"/><h3 className="font-semibold">{rows.length?"No matching administrators":"No administrators created yet"}</h3><p className="text-sm text-muted-foreground">{rows.length?"Try another search.":"Create your first monitoring administrator to get started."}</p>{!rows.length&&<Button variant="outline" onClick={()=>choose("create",null)}>Create administrator</Button>}</div>:<div className="overflow-auto"><table className="w-full text-sm"><thead><tr>{["Account","Status","Download access","Actions"].map(h=><th key={h} className="text-left p-3">{h}</th>)}</tr></thead><tbody>{filtered.map(r=><tr key={r.id} className="border-t align-middle"><td className="p-3"><p className="font-medium">{r.username}</p><p className="text-xs text-muted-foreground break-all">{r.email||"Not set"}</p></td><td className="p-3"><Badge variant={r.role==="admin_disabled"?"destructive":r.role==="admin_pending"?"secondary":"outline"}>{r.role==="admin_pending"?"Password change required":r.role==="admin_disabled"?"Disabled":"Active"}</Badge></td><td className="p-3"><Badge variant={r.download_access?"outline":"secondary"}>{r.download_access?"Granted":"Denied"}</Badge></td><td className="p-3"><div className="flex flex-wrap gap-2"><Button variant="outline" size="sm" onClick={()=>choose("edit",r)}><Pencil className="h-3.5 w-3.5 mr-1"/>Edit</Button><Button variant="outline" size="sm" disabled={r.role==="admin_disabled"} onClick={()=>choose("reset",r)}><KeyRound className="h-3.5 w-3.5 mr-1"/>Reset password</Button><Button variant="outline" size="sm" onClick={()=>choose("access",r)}>{r.role==="admin_disabled"?<UserCheck className="h-3.5 w-3.5 mr-1"/>:<UserX className="h-3.5 w-3.5 mr-1"/>}{r.role==="admin_disabled"?"Enable":"Disable"}</Button><Button variant="outline" size="sm" disabled={r.role==="admin_disabled"&&!r.download_access} onClick={()=>choose("download",r)}><Download className="h-3.5 w-3.5 mr-1"/>{r.download_access?"Revoke downloads":"Grant downloads"}</Button></div></td></tr>)}</tbody></table></div>}
 </section>
 <Dialog open={action!==null} onOpenChange={v=>{if(!v&&!busy)choose(null,null);}}><DialogContent className="max-w-lg max-h-[90vh] overflow-y-auto"><DialogHeader><DialogTitle>{title}</DialogTitle><DialogDescription>{description}</DialogDescription></DialogHeader>
 <form className="space-y-4" onSubmit={submit}>
 {selected&&<div className="rounded-lg bg-muted/40 p-3 text-sm"><p className="font-semibold">{selected.username}</p><p className="text-muted-foreground">{selected.email||"Email not configured"}</p></div>}
 {(action==="create"||action==="edit")&&<><label className="block text-sm font-medium">Username<Input className="mt-1" required minLength={3} maxLength={100} value={username} onChange={e=>setUsername(e.target.value)} disabled={busy}/></label><label className="block text-sm font-medium">Email<Input className="mt-1" required type="email" value={email} onChange={e=>setEmail(e.target.value)} disabled={busy}/></label></>}
 {(action==="create"||action==="reset")&&<><label className="block text-sm font-medium">Temporary password</label><div className="flex gap-2"><Input aria-label="Temporary password" required type={show?"text":"password"} autoComplete="new-password" minLength={action==="create"?8:14} value={password} onChange={e=>setPassword(e.target.value)} disabled={busy}/><Button type="button" variant="outline" aria-label={show?"Hide password":"Show password"} onClick={()=>setShow(!show)}>{show?<EyeOff className="h-4 w-4"/>:<Eye className="h-4 w-4"/>}</Button></div><p className="text-xs text-muted-foreground">{action==="create"?"At least 8 characters, one uppercase letter and one number. Share securely.":"14+ characters, uppercase, lowercase, number and symbol. Exclude username. Share securely."}</p><label className="block text-sm font-medium">Confirm temporary password<Input className="mt-1" required type="password" autoComplete="new-password" value={repeat} onChange={e=>setRepeat(e.target.value)} disabled={busy}/></label></>}
 <div className="rounded-xl border p-3 space-y-3"><h3 className="flex items-center gap-2 text-sm font-semibold"><LockKeyhole className="h-4 w-4 text-primary"/>Security confirmation</h3><label className="block text-sm">Reason for this action<Input className="mt-1" required minLength={5} maxLength={500} value={reason} onChange={e=>setReason(e.target.value)} disabled={busy}/></label><label className="block text-sm">Your current Superadmin password<Input className="mt-1" required type="password" autoComplete="current-password" value={current} onChange={e=>setCurrent(e.target.value)} disabled={busy}/></label></div>
 {error&&<p role="alert" className="text-sm text-destructive">{error}</p>}
 <DialogFooter><Button type="button" variant="outline" disabled={busy} onClick={()=>choose(null,null)}>Cancel</Button><Button type="submit" disabled={busy}>{busy?"Saving…":title}</Button></DialogFooter></form></DialogContent></Dialog>
 </DashboardLayout>;
}
