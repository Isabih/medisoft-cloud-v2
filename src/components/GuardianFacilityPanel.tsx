import {Card,CardContent,CardHeader,CardTitle} from "@/components/ui/card";
import {ShieldCheck,Clock,Database} from "lucide-react";
import {kigaliTime,elapsed} from "@/lib/kigali-time";
const count=(v:unknown)=>typeof v==="number"&&Number.isFinite(v)?v.toLocaleString("en-GB"):"Unavailable";
export function GuardianFacilityPanel({center:c}:{center:any}){
 const d=c.comparison||{},g=c.guardian_diagnosis;
 const io=String(c.replica_io||"unknown").toLowerCase(),sql=String(c.replica_sql||"unknown").toLowerCase();
 const sent=Date.parse(c.heartbeat_sent_at||""),received=Date.parse(c.heartbeat_received_at||"");
 const delay=Number.isFinite(sent)&&Number.isFinite(received)?(received-sent)/1000:null;
 const a=d.local_orders_exact,b=d.cloud_orders_exact;
 const exact=typeof a==="number"&&typeof b==="number";
 const delta=exact?a-b:d.estimated_difference;
 const reason=io==="connecting"||["no","off"].includes(io)?"Receiver is not running; incoming replication may be delayed.": ["no","off"].includes(sql)?"SQL applier is stopped; received transactions may not be applied.":typeof c.seconds_behind==="number"&&c.seconds_behind>0?"Replica reports lag; delayed application may explain differences.":delta!=null&&delta!==0?"Counts differ; no proven cause without a comparable checkpoint.": "No confirmed count discrepancy; record equality not verified.";
 return <div className="space-y-4">
 <Card><CardHeader className="pb-2"><CardTitle className="flex items-center gap-2 text-base"><Clock className="h-4 w-4 text-primary"/>Communication & replication timing · CAT</CardTitle></CardHeader><CardContent className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
 {[["Last sent",kigaliTime(c.heartbeat_sent_at)],["Last received",kigaliTime(c.heartbeat_received_at)],["Reported heartbeat difference",delay===null?"Unavailable":delay<0?"Clock mismatch":delay+" seconds"],["IO Connecting duration",io==="connecting"?elapsed(c.io_connecting_observed_seconds):["yes","on","no","off"].includes(io)?"Not connecting":"Unknown"]].map(([label,value])=><div key={label} className="rounded-xl border p-3"><p className="text-xs text-muted-foreground">{label}</p><p className="font-semibold mt-2 break-words">{value}</p></div>)}
 <p className="text-xs text-muted-foreground sm:col-span-2 xl:col-span-4">Heartbeat timestamps depend on source clock accuracy; they do not measure replication lag. {io==="connecting"?"Observed since "+kigaliTime(c.io_connecting_since)+". Duration is a lower bound from retained consecutive samples.":""}</p></CardContent></Card>
 <Card><CardHeader className="pb-2"><CardTitle className="flex items-center gap-2 text-base"><Database className="h-4 w-4 text-primary"/>Orders synchronization</CardTitle></CardHeader><CardContent className="space-y-3">
 <div className="grid gap-3 sm:grid-cols-3">{[["Local orders",exact?a:d.local_orders_estimate],["Cloud orders",exact?b:d.cloud_orders_estimate],[exact?"Exact count difference (unmatched time)":"Estimated difference",delta]].map(([label,value])=><div key={String(label)} className="rounded-xl border p-4"><p className="text-xs text-muted-foreground">{label}</p><p className="text-2xl font-bold">{count(value)}</p></div>)}</div>
 <p className="text-sm">{exact?"Exact individual counts; not proof of matched-checkpoint integrity.":"Estimated counts only; not confirmed missing records."}</p><p className="text-sm">{reason}</p>
 <div className="grid sm:grid-cols-2 gap-2 text-xs text-muted-foreground"><p>Local agent sample: {kigaliTime(c.heartbeat_sent_at)}</p><p>Cloud MySQL clock: {kigaliTime(d.cloud_clock)}</p><p>Local exact count: {count(a)}</p><p>Cloud exact count: {count(b)}</p><p>Cloud orders today: {count(d.cloud_orders_today)}</p><p>Reported lag: {c.seconds_behind==null?"Unavailable":c.seconds_behind+"s"}</p></div>
 <details className="text-sm border rounded-lg p-3"><summary className="cursor-pointer font-medium">View schema, indexes and verification details</summary><div className="space-y-2 mt-2 text-xs break-words"><p>Cloud columns: {d.columns?.map((x:any)=>x.COLUMN_NAME+" ("+x.DATA_TYPE+")").join(", ")||"Unavailable"}</p><p>Cloud indexes: {d.indexes?.map((x:any)=>x.INDEX_NAME+": "+x.COLUMN_NAME).join(", ")||"Unavailable"}</p><p>{d.exact_reason}</p><p>{d.today_reason}</p></div></details>
 </CardContent></Card>
 <Card><CardHeader className="pb-2"><CardTitle className="flex items-center gap-2 text-base"><ShieldCheck className="h-4 w-4 text-primary"/>Guardian diagnosis</CardTitle></CardHeader><CardContent className="space-y-3">
 <div className="grid gap-2 sm:grid-cols-3">{[["IO",c.replica_io],["SQL",c.replica_sql],["VPN (agent)",c.vpn_status],["Internet (agent)",c.internet_status],["MySQL (agent)",c.mysql_status],["Cloud TCP probe",g?.checks?.source_tcp]].map(([label,value])=><div key={label} className="rounded-lg border p-3"><p className="text-xs text-muted-foreground">{label}</p><p className="font-semibold">{value||"Unverified"}</p></div>)}</div>
 <p className="text-sm font-semibold">{g?.reason||reason}</p><p className="text-sm text-muted-foreground">{g?.suggested_solution||"Review current replica status and fresh source telemetry. No automatic repair is performed."}</p><p className="text-xs text-muted-foreground">Evidence confidence: {g?.confidence||"Unverified"} · Checked: {kigaliTime(g?.checked_at)}</p>
 </CardContent></Card></div>;
}
