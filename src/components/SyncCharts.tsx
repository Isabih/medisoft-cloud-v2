import {useQuery} from "@tanstack/react-query";
import {fetchSyncActivity} from "@/lib/api";
import {AreaChart,Area,BarChart,Bar,Cell,XAxis,YAxis,CartesianGrid,Tooltip,ResponsiveContainer} from "recharts";
import {Button} from "@/components/ui/button";
export function SyncCharts({centers=[]}:{centers?:any[]}){
 const {data,isLoading,isError,refetch}=useQuery({queryKey:["sync-activity"],queryFn:async()=>(await fetchSyncActivity()).data,refetchInterval:60000});
 const activity=Array.isArray(data?.sync_activity)?data.sync_activity:[];
 const risks=centers.map(c=>{
 const io=String(c.replica_io||"").toLowerCase(),sql=String(c.replica_sql||"").toLowerCase();
 if(!["yes","on","no","off","connecting"].includes(io)||!["yes","on","no","off"].includes(sql)||!Number.isFinite(c.heartbeat_age_minutes)||c.heartbeat_age_minutes<0)return null;
 const risk=Math.min(100,(c.heartbeat_age_minutes>=3?40:0)+(!["yes","on"].includes(io)?30:0)+(!["yes","on"].includes(sql)?30:0)+(typeof c.seconds_behind==="number"&&c.seconds_behind>60?20:0));
 return {name:c.name||c.foss_id,risk};
 }).filter(Boolean) as {name:string;risk:number}[];
 const empty=(message:string)=><div className="h-[200px] flex flex-col items-center justify-center gap-2 text-center text-sm text-muted-foreground border border-dashed rounded-xl p-3">{message}{isError&&<Button variant="outline" size="sm" onClick={()=>refetch()}>Retry</Button>}</div>;
 return <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 min-w-0">
 <section className="glass-panel rounded-xl border p-4 min-w-0"><h3 className="font-semibold text-sm">Sync Activity (24h)</h3><p className="text-xs text-muted-foreground mb-3">Authenticated agent reports/hour · CAT</p>{isLoading?empty("Loading activity…"):isError?empty("Activity request failed"):!activity.length?empty("No authenticated reports in the last 24 hours"): <ResponsiveContainer width="100%" height={200}><AreaChart data={activity}><CartesianGrid strokeDasharray="3 3"/><XAxis dataKey="hour" tickFormatter={v=>String(v).slice(-5)} tick={{fontSize:10}}/><YAxis allowDecimals={false} width={35} tick={{fontSize:10}}/><Tooltip/><Area type="linear" dataKey="reports" name="Agent reports" stroke="#0d9488" fill="#0d948833" isAnimationActive={false}/></AreaChart></ResponsiveContainer>}</section>
 <section className="glass-panel rounded-xl border p-4 min-w-0"><h3 className="font-semibold text-sm">Data Volume/Hour (MB)</h3><p className="text-xs text-muted-foreground mb-3">Actual replication transfer volume</p>{empty("Not measured. Replication byte counters need to be collected before this chart can show real traffic.")}</section>
 <section className="glass-panel rounded-xl border p-4 min-w-0"><h3 className="font-semibold text-sm">Risk Score by Center</h3><p className="text-xs text-muted-foreground mb-3">Operational risk · heartbeat, IO, SQL and lag</p>{!risks.length?empty("No sufficient current telemetry"): <ResponsiveContainer width="100%" height={200}><BarChart data={risks} layout="vertical"><XAxis type="number" domain={[0,100]} tick={{fontSize:10}}/><YAxis type="category" dataKey="name" width={75} tick={{fontSize:10}}/><Tooltip/><Bar dataKey="risk" name="Risk score" radius={[0,4,4,0]} isAnimationActive={false}>{risks.map((r,i)=><Cell key={i} fill={r.risk>=60?"#dc2626":r.risk>=30?"#d97706":"#0d9488"}/>)}</Bar></BarChart></ResponsiveContainer>}<p className="text-xs text-muted-foreground mt-2">Heartbeat stale +40; IO issue +30; SQL issue +30; lag over 60s +20. Maximum 100. Unknown inputs excluded; not a data integrity score. {centers.length-risks.length} center(s) unscored.</p></section>
 </div>;
}
