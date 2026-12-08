import {useEffect,useState} from "react";
import {useNavigate} from "react-router-dom";
import {useAuth} from "@/hooks/use-auth";
import {Button} from "@/components/ui/button";
import {Input} from "@/components/ui/input";
import {ShieldCheck} from "lucide-react";
import api from "@/lib/api";

export default function SuperadminAccount(){
 const {logout}=useAuth();
 const navigate=useNavigate();
 const [profile,setProfile]=useState<{username:string;email:string|null}|null>(null);
 const [username,setUsername]=useState("");
 const [current,setCurrent]=useState("");
 const [next,setNext]=useState("");
 const [repeat,setRepeat]=useState("");
 const [busy,setBusy]=useState(false);
 const [error,setError]=useState("");
 const [notice,setNotice]=useState("");
 const load=async()=>{try{setError("");const {data}=await api.get("/superadmin/me");setProfile(data);setUsername(data.username);}catch{setError("Unable to load your account. Retry.");}};
 useEffect(()=>{void load();},[]);
 async function submit(e:React.FormEvent){
 e.preventDefault();setError("");setNotice("");
 if(next!==repeat){setError("New passwords do not match.");return;}
 if(next&&new TextEncoder().encode(next).length>72){setError("Password exceeds 72 UTF-8 bytes.");return;}
 setBusy(true);
 try{const {data}=await api.patch("/superadmin/me",{username:username.trim(),current_password:current,new_password:next||null});
 if(data.sign_in_again){logout();sessionStorage.setItem("medisoft_logout_reason","Account updated successfully");navigate("/login",{replace:true});}else setNotice("No account changes detected.");
 }catch(e:any){setError(typeof e?.response?.data?.detail==="string"?e.response.data.detail:"Account update failed.");}
 finally{setCurrent("");setNext("");setRepeat("");setBusy(false);}
 }
 return <section className="glass-panel rounded-2xl border p-5 mb-6 space-y-4"><h2 className="font-semibold flex items-center gap-2"><ShieldCheck className="text-primary"/>My Account</h2>
 <p className="text-sm text-muted-foreground">Update your own Superadmin credentials. Your role and email remain unchanged. Saving a change requires signing in again.</p>
 {error&&<p role="alert" className="text-destructive text-sm">{error}</p>}{notice&&<p role="status" className="text-primary text-sm">{notice}</p>}
 {!profile?<Button variant="outline" onClick={load}>Reload account</Button>:<form onSubmit={submit} className="space-y-4">
 <div className="grid sm:grid-cols-2 gap-3"><label>Username<Input required minLength={3} maxLength={100} autoComplete="username" value={username} onChange={e=>setUsername(e.target.value)} disabled={busy}/></label><label>Email (read only)<Input readOnly value={profile.email||"Not configured"}/></label></div>
 <label className="block">Current password<Input required type="password" autoComplete="current-password" value={current} onChange={e=>setCurrent(e.target.value)} disabled={busy}/></label>
 <div className="grid sm:grid-cols-2 gap-3"><label>New password (optional)<Input type="password" autoComplete="new-password" minLength={14} value={next} onChange={e=>setNext(e.target.value)} disabled={busy}/></label><label>Confirm new password<Input type="password" autoComplete="new-password" required={!!next} value={repeat} onChange={e=>setRepeat(e.target.value)} disabled={busy}/></label></div>
 <p className="text-xs text-muted-foreground">Leave new password blank to change only your username. New passwords require at least 14 characters, upper and lowercase letters, a number and a symbol, and must not contain the username.</p>
 <Button type="submit" disabled={busy||!current||(username.trim()===profile.username&&!next)}>{busy?"Saving…":"Save account changes"}</Button>
 </form>}</section>;
}
