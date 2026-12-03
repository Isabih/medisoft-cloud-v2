import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Database, RefreshCw, Clock, Server } from "lucide-react";
import { cn } from "@/lib/utils";

const number=(v:unknown)=>v==null?"—":Number(v).toLocaleString("en-GB");
const size=(v:unknown)=>v==null?"—":Number(v).toFixed(2)+" MB";
const time=(v:unknown)=>{if(!v)return "—";const d=new Date(String(v));return Number.isNaN(d.getTime())?"—":d.toLocaleString("en-GB",{timeZone:"Africa/Kigali"})+" CAT";};
const status=(v:unknown)=>String(v??"unknown");
export function OrdersComparisonPanel({data,loading,error,onRefresh}:{data:any;loading:boolean;error:boolean;onRefresh:()=>void}) {
  const d=data;
  const pct=d?.count_similarity_percent;
  const rep=d?.replication;
  const rows=[
    ["MySQL connectivity",status(d?.local_status),status(d?.cloud_status)],
    ["Orders rows (estimated)",number(d?.local_orders_estimate),number(d?.cloud_orders_estimate)],
    ["Orders rows (exact)",d?.local_orders_exact==null?"Not reported":number(d.local_orders_exact),d?.cloud_orders_exact==null?(d?.exact_reason??"Unavailable"):number(d.cloud_orders_exact)],
    ["Orders today",number(d?.local_orders_today),number(d?.cloud_orders_today)],
    ["Orders table size",size(d?.local_orders_mb),size(d?.cloud_orders_mb)],
    ["Orders table available",d?.local_orders_estimate!=null?"Reported":"Unknown",d?.cloud_orders_tables===1?"Visible":"Unknown"],
    ["Clock sample",time(d?.local_clock),time(d?.cloud_clock)],
    ["Last report / check",time(d?.local_received_at),time(d?.checked_at)],
  ];
  return <Card className="rounded-2xl shadow-sm">
    <CardHeader className="flex flex-row items-start justify-between gap-3">
      <div><CardTitle className="flex items-center gap-2"><Database className="h-5 w-5 text-primary"/> Orders synchronization comparison</CardTitle><p className="mt-1 text-xs text-muted-foreground">Only the orders table is compared. All timestamps displayed in Rwanda time.</p></div>
      <button type="button" onClick={onRefresh} disabled={loading} className="flex items-center gap-2 rounded-lg border px-3 py-2 text-xs font-semibold"><RefreshCw className={cn("h-4 w-4",loading&&"animate-spin")}/>Refresh</button>
    </CardHeader>
    <CardContent className="space-y-4">
      {d?.metadata_reason&&<p className="rounded-lg border border-warning/30 bg-warning/5 p-3 text-sm">{d.metadata_reason}</p>}
      {error&&<p className="rounded-lg bg-destructive/10 p-3 text-sm text-destructive">Comparison unavailable. Check backend and database permissions.</p>}
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="rounded-xl border p-4"><p className="text-xs text-muted-foreground">Estimated count similarity</p><p className="mt-1 text-2xl font-semibold tabular-nums">{pct==null?"—":pct.toFixed(2)+"%"}</p>{pct!=null&&<div className="mt-2 h-2 overflow-hidden rounded-full bg-muted"><div className="h-full bg-primary" style={{width:pct+"%"}}/></div>}<p className="mt-2 text-xs text-muted-foreground">Not a verified data match</p></div>
        <div className="rounded-xl border p-4"><p className="text-xs text-muted-foreground">Local minus cloud (estimated)</p><p className="mt-1 text-2xl font-semibold tabular-nums">{number(d?.estimated_difference)}</p><p className="mt-2 text-xs text-muted-foreground">Positive = local estimate larger</p></div>
        <div className="rounded-xl border p-4"><p className="text-xs text-muted-foreground">Replication delay</p><p className="mt-1 text-2xl font-semibold tabular-nums">{rep?.seconds_behind==null?"Unknown":rep.seconds_behind+" s"}</p><p className="mt-2 text-xs text-muted-foreground">IO {rep?.io_running??"Unknown"} · SQL {rep?.sql_running??"Unknown"}</p></div>
      </div>
      <div className="overflow-x-auto rounded-xl border"><table className="w-full text-sm"><thead className="bg-muted/70"><tr><th className="p-3 text-left">Measurement</th><th className="p-3 text-left"><span className="inline-flex items-center gap-2"><Server className="h-4 w-4"/>Local source</span></th><th className="p-3 text-left"><span className="inline-flex items-center gap-2"><Database className="h-4 w-4"/>Cloud replica</span></th></tr></thead><tbody>{rows.map(([label,l,r])=><tr className="border-t hover:bg-muted/30" key={label}><th className="p-3 text-left font-medium">{label}</th><td className="p-3 tabular-nums">{l}</td><td className="p-3 tabular-nums">{r}</td></tr>)}</tbody></table></div>
      <div className="grid gap-3 md:grid-cols-2"><div className="rounded-xl border p-3"><p className="text-xs font-semibold">Cloud orders columns</p><p className="mt-2 text-xs text-muted-foreground break-words">{d?.columns?.map((c:any)=>c.COLUMN_NAME+" ("+c.DATA_TYPE+")").join(", ")||"Unavailable"}</p></div><div className="rounded-xl border p-3"><p className="text-xs font-semibold">Cloud orders indexes</p><p className="mt-2 text-xs text-muted-foreground break-words">{d?.indexes?.map((c:any)=>c.INDEX_NAME+": "+c.COLUMN_NAME).join(", ")||"Unavailable"}</p></div></div>
      <p className="flex gap-2 text-xs text-muted-foreground"><Clock className="h-4 w-4 shrink-0"/>{d?.today_reason??"Daily order count not yet available"}. Local daily and exact counts require an updated agent. Local clock is the agent sample, not a synchronized live clock. Estimates cannot prove replication integrity; exact comparable snapshots are required.</p>
    </CardContent>
  </Card>;
}
