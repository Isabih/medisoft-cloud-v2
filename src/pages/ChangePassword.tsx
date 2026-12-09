import {useState} from "react";
import {useAuth} from "@/hooks/use-auth";
import {useNavigate} from "react-router-dom";
import {Input} from "@/components/ui/input";
import {Button} from "@/components/ui/button";
import api from "@/lib/api";
export default function ChangePassword(){
 const {logout,user}=useAuth();
 const firstLogin=user?.role==="admin_pending";const navigate=useNavigate();
 const [current,setCurrent]=useState("");const [next,setNext]=useState("");const [repeat,setRepeat]=useState("");const [error,setError]=useState("");const [busy,setBusy]=useState(false);
 async function submit(e:React.FormEvent){e.preventDefault();if(next!==repeat){setError("Passwords do not match");return;}if(firstLogin&&(next.length<8||!/[A-Z]/.test(next)||!/[0-9]/.test(next))){setError("Use at least 8 characters, one capital letter and one number.");return;}setBusy(true);setError("");try{await api.post("/auth/change-password",{current_password:current,new_password:next});logout();navigate("/login",{replace:true});}catch(e:any){setError(typeof e?.response?.data?.detail==="string"?e.response.data.detail:"Password change failed");}finally{setBusy(false);setCurrent("");setNext("");setRepeat("");}}
 return <div className="min-h-screen medisoft-login grid place-items-center p-4"><form className="medisoft-login-form rounded-2xl p-7 w-full max-w-md space-y-4" onSubmit={submit}><h1 className="text-xl font-bold">Secure your account</h1><p>{firstLogin?"Choose a new password of at least 8 characters, one capital letter and one number.":"Choose a new password of at least 14 characters with uppercase, lowercase, numbers and symbols. Do not include your username."}</p><label className="block">Current password<Input type="password" required autoComplete="current-password" value={current} onChange={e=>setCurrent(e.target.value)}/></label><label className="block">New password<Input type="password" required minLength={firstLogin?8:14} autoComplete="new-password" value={next} onChange={e=>setNext(e.target.value)}/></label><label className="block">Confirm new password<Input type="password" required autoComplete="new-password" value={repeat} onChange={e=>setRepeat(e.target.value)}/></label>{error&&<p role="alert" className="text-destructive">{error}</p>}<Button disabled={busy} type="submit">Change password and sign in again</Button><Button variant="ghost" type="button" onClick={()=>{logout();navigate("/login");}}>Sign out</Button></form></div>;
}
