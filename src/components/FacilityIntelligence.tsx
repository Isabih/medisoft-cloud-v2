import {useQuery} from "@tanstack/react-query";
import {LineChart,Line,XAxis,YAxis,Tooltip,ResponsiveContainer} from "recharts";
import api from "@/lib/api";
import {kigaliTime} from "@/lib/kigali-time";

type Metric={channel:string;observed_at:string;stale:boolean;bytes_per_second:number|null;handler_operations_per_second:number|null;received_mb_hour:number|null;covered_seconds:number;configuration_state?:string;findings?:string[];registry_matches:number|null;filter_count:number|null};
type Point={at:string;received_mb:number|null;coverage_seconds:number};
const number=(v:number|null|undefined)=>typeof v==="number"&&Number.isFinite(v)?v.toLocaleString("en-GB",{maximumFractionDigits:3}):"Unavailable";
export default function FacilityIntelligence({channel}:{channel:string|null|undefined}){
 const metrics=useQuery<{channels:Metric[];configuration:Record<string,string>}>({queryKey:["intelligent-metrics"],queryFn:async()=> (await api.get("/reports/intelligent-metrics")).data,enabled:!!channel,refetchInterval:30000,retry:false});
 const trend=useQuery<{points:Point[]}>({queryKey:["intelligent-trends",channel],queryFn:async()=> (await api.get("/reports/intelligent-trends",{params:{channel}})).data,enabled:!!channel,refetchInterval:60000,retry:false});
 if(!channel)return <p className="text-sm">No registered replication channel.</p>;
 const m=metrics.data?.channels.find(r=>r.channel===channel);
 const stale=!!m&&(m.stale||Date.now()-Date.parse(m.observed_at)>60000);
 return <section className="glass-panel border rounded-xl p-4 space-y-4">
 <h3 className="font-semibold">Replication intelligence · {channel}</h3>
 {metrics.isError?<p role="alert" className="text-sm text-destructive">Intelligent metrics unavailable. Check backend, migration and collector.</p>:metrics.isLoading?<p>Loading measurements…</p>:!m?<p>No retained measurements for this channel.</p>:<>
 <p className="text-xs text-muted-foreground">Observed {kigaliTime(m.observed_at)} · {stale?"Stale":"Recent"}</p>
 <div className="grid grid-cols-2 lg:grid-cols-3 gap-3">{[["Received bytes/sec",stale?"Stale":number(m.bytes_per_second)],["Handler operations/sec",stale?"Stale":number(m.handler_operations_per_second)],["Received MB / trailing hour",number(m.received_mb_hour)],["Measured seconds",number(m.covered_seconds)],["Registry matches",number(m.registry_matches)],["Channel filters",number(m.filter_count)]].map(([label,v])=><div key={label} className="border rounded-lg p-3"><p className="text-xs text-muted-foreground">{label}</p><p className="font-semibold">{v}</p></div>)}</div>
 <p className="text-xs text-muted-foreground">Received bytes include protocol traffic. Handler operations are not committed row counts. Hourly coverage may be incomplete.</p>
 <p className="text-sm">Findings: {stale?"Historical observation; refresh required":m.findings?.join(", ")||"No findings reported"}</p></>}
 <p className="text-sm">Configuration: {metrics.isError?"Unavailable":metrics.data?.configuration?.[channel]??m?.configuration_state??"Unverified"}</p>
 <h4 className="font-medium">Received data · last 24 hours (CAT)</h4>
 {trend.isError?<p role="alert">Historical trend unavailable.</p>:trend.data?.points?.length?<div className="h-56"><ResponsiveContainer width="100%" height="100%"><LineChart data={trend.data.points}><XAxis dataKey="at" tickFormatter={v=>new Date(v).toLocaleTimeString("en-GB",{timeZone:"Africa/Kigali",hour:"2-digit",minute:"2-digit"})}/><YAxis/><Tooltip labelFormatter={v=>kigaliTime(String(v))}/><Line dataKey="received_mb" name="Received MB / five-minute bucket" stroke="#0d9488" connectNulls={false} dot={false}/></LineChart></ResponsiveContainer></div>:<p className="text-sm text-muted-foreground">No historical samples available yet.</p>}
 <p className="text-xs">Orders integrity requires independently aligned snapshots; throughput does not establish integrity.</p>
 </section>;
}
