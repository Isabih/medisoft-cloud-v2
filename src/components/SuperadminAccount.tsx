import {useEffect,useState} from "react";
import {useNavigate} from "react-router-dom";
import {useAuth} from "@/hooks/use-auth";
import {Button} from "@/components/ui/button";
import {Input} from "@/components/ui/input";
import {Dialog,DialogContent,DialogTitle,DialogDescription,DialogHeader,DialogFooter} from "@/components/ui/dialog";
import {ShieldCheck,UserRound,KeyRound,Eye,EyeOff,CheckCircle2,Circle} from "lucide-react";
import api from "@/lib/api";

export default function SuperadminAccount(){
 const {logout}=useAuth();
 const navigate=useNavigate();
 const [profile,setProfile]=useState<{username:string;email:string|null}|null>(null);
 const [mode,setMode]=useState<"username"|"password"|null>(null);
 const [username,setUsername]=useState("");
 const [current,setCurrent]=useState("");
 const [next,setNext]=useState("");
 const [repeat,setRepeat]=useState("");
 const [show,setShow]=useState(false);
 const [busy,setBusy]=useState(false);
 const [loading,setLoading]=useState(true);
 const [error,setError]=useState("");
 const load=async()=>{setLoading(true);try{setError("");const {data}=await api.get("/superadmin/me");setProfile(data);setUsername(data.username);}catch{setError("Unable to load your account. Retry.");}finally{setLoading(false);}};
 useEffect(()=>{void load();},[]);
 function clear(){setCurrent("");setNext("");setRepeat("");setShow(false);setError("");}
 function open(m:"username"|"password"){clear();setUsername(profile?.username||"");setMode(m);}
 const rules:[string,boolean][]=[["14 or more characters",next.length>=14],["Uppercase and lowercase letters",/[A-Z]/.test(next)&&/[a-z]/.test(next)],["At least one number",/[0-9]/.test(next)],["At least one symbol",/[^A-Za-z0-9]/.test(next)],["Does not contain your username",!!next&&!next.toLowerCase().includes(username.toLowerCase())],["At most 72 UTF-8 bytes",new TextEncoder().encode(next).length<=72]];
 async function submit(e:React.FormEvent){
 e.preventDefault();setError("");
 if(!profile||!mode)return;
 if(mode==="password"&&(!rules.every(r=>r[1])||next!==repeat)){setError("Complete all password requirements and confirm your password.");return;}
 setBusy(true);
 try{const {data}=await api.patch("/superadmin/me",{username:mode==="username"?username.trim():profile.username,current_password:current,new_password:mode==="password"?next:null});
 if(data.sign_in_again){logout();sessionStorage.setItem("medisoft_logout_reason","Account updated successfully");navigate("/login",{replace:true});}else {setMode(null);clear();}
 }catch(e:any){setError(typeof e?.response?.data?.detail==="string"?e.response.data.detail:"Account update failed.");}
 finally{setCurrent("");setNext("");setRepeat("");setBusy(false);}
 }
 return <section className="glass-panel rounded-2xl border p-5 mb-6 space-y-4">
 <div className="flex items-center gap-3"><div className="rounded-xl bg-primary/10 p-3"><ShieldCheck className="text-primary h-6 w-6"/></div><div><h2 className="font-semibold text-lg">My Account</h2><p className="text-sm text-muted-foreground">Manage your own Super Administrator credentials.</p></div></div>
 {loading?<p role="status" className="text-sm text-muted-foreground">Loading account…</p>:!profile?<div role="alert" className="flex flex-wrap items-center gap-3 text-destructive text-sm">{error}<Button variant="outline" onClick={load}>Retry</Button></div>:<>
 <div className="grid sm:grid-cols-3 gap-4 border-y py-4"><div><p className="text-xs text-muted-foreground">Username</p><p className="font-semibold break-all">{profile.username}</p></div><div><p className="text-xs text-muted-foreground">Email</p><p className="font-semibold break-all">{profile.email||"Not configured"}</p></div><div><p className="text-xs text-muted-foreground">Role</p><p className="font-semibold text-primary">Super Administrator</p></div></div>
 <div className="flex flex-wrap gap-2"><Button variant="outline" onClick={()=>open("username")}><UserRound className="mr-2 h-4 w-4"/>Change username</Button><Button variant="outline" onClick={()=>open("password")}><KeyRound className="mr-2 h-4 w-4"/>Change password</Button></div></>}
 <Dialog open={mode!==null} onOpenChange={v=>{if(!v&&!busy){setMode(null);clear();}}}><DialogContent className="max-w-md max-h-[90vh] overflow-y-auto">
 <DialogHeader><DialogTitle>{mode==="username"?"Change your username":"Change your password"}</DialogTitle><DialogDescription>Confirm your identity. A successful change signs you out of existing sessions.</DialogDescription></DialogHeader>
 <form onSubmit={submit} className="space-y-4">
 {mode==="username"&&<label className="block text-sm font-medium">New username<Input className="mt-1" required minLength={3} maxLength={100} autoComplete="username" value={username} onChange={e=>setUsername(e.target.value)} disabled={busy}/></label>}
 <label className="block text-sm font-medium">Current password<Input className="mt-1" required type="password" autoComplete="current-password" value={current} onChange={e=>setCurrent(e.target.value)} disabled={busy}/></label>
 {mode==="password"&&<><label className="block text-sm font-medium">New password</label><div className="flex gap-2"><Input aria-label="New password" required type={show?"text":"password"} autoComplete="new-password" minLength={14} value={next} onChange={e=>setNext(e.target.value)} disabled={busy}/><Button type="button" variant="outline" aria-label={show?"Hide password":"Show password"} onClick={()=>setShow(!show)}>{show?<EyeOff className="h-4 w-4"/>:<Eye className="h-4 w-4"/>}</Button></div>
 <div className="rounded-lg bg-muted/40 p-3 space-y-1"><div className="flex gap-1 mb-2">{rules.map((r,i)=><div key={r[0]} className={"h-1.5 flex-1 rounded transition-colors "+(i<rules.filter(x=>x[1]).length&&next?"bg-primary":"bg-muted-foreground/20")}/>)}</div>{rules.map(([label,ok])=><p key={label} className={"flex items-center gap-2 text-xs "+(ok&&next?"text-primary":"text-muted-foreground")}>{ok&&next?<CheckCircle2 className="h-3.5 w-3.5"/>:<Circle className="h-3.5 w-3.5"/>}{label}</p>)}</div>
 <label className="block text-sm font-medium">Confirm new password<Input className="mt-1" type="password" autoComplete="new-password" required value={repeat} onChange={e=>setRepeat(e.target.value)} disabled={busy}/></label></>}
 {error&&<p role="alert" className="text-sm text-destructive">{error}</p>}
 <DialogFooter><Button type="button" variant="outline" disabled={busy} onClick={()=>{setMode(null);clear();}}>Cancel</Button><Button type="submit" disabled={busy||!current||(mode==="username"?username.trim()===profile?.username:!rules.every(r=>r[1])||next!==repeat)}>{busy?"Saving…":"Save changes"}</Button></DialogFooter>
 </form></DialogContent></Dialog></section>;
}
