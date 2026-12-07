import { useState } from "react";
import api from "@/lib/api";
import { useQuery } from "@tanstack/react-query";
import { DashboardLayout } from "@/components/DashboardLayout";
import { PageHeader } from "@/components/DashboardWidgets";
import { RwandaMap } from "@/components/RwandaMap";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { fetchOperationsSummary, fetchOperationsMap, fetchCentersLive } from "@/lib/api";
import { LIVE_QUERY_OPTIONS } from "@/lib/query";
import { PROVINCES_DISTRICTS } from "@/lib/types";
import type { OperationsSummary, CenterMapPoint, CenterLive } from "@/lib/types";
import {
  Building2, Wifi, WifiOff, CheckCircle2, XCircle,
  Database, Bell, ShieldAlert, Timer, Activity,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { Link } from "react-router-dom";

const regionKey=(v:unknown)=>String(v??"").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g,"").replace(/\b(province|district|city|ville|de|of)\b/g,"").replace(/[^a-z]/g,"").replace(/^(nord|north)$/,"northern").replace(/^(sud|south)$/,"southern").replace(/^(est|east)$/,"eastern").replace(/^(ouest|west)$/,"western");
const Stat = ({
  title, value, icon, tone = "default", hint,
}: {
  title: string; value: string | number; icon: React.ReactNode;
  tone?: "default" | "success" | "warning" | "danger"; hint?: string;
}) => {
  const toneMap = {
    default: "bg-card border",
    success: "border-success/30 bg-success/5",
    warning: "border-warning/30 bg-warning/5",
    danger: "border-destructive/30 bg-destructive/5",
  };
  const iconMap = {
    default: "bg-primary/10 text-primary",
    success: "bg-success/15 text-success",
    warning: "bg-warning/15 text-warning",
    danger: "bg-destructive/15 text-destructive",
  };
  return (
    <div className={cn("rounded-2xl p-4 shadow-sm", toneMap[tone])}>
      <div className="flex items-start justify-between gap-2">
        <div>
          <p className="text-xs uppercase tracking-wide text-muted-foreground">{title}</p>
          <p className="mt-1 text-2xl font-semibold tabular-nums">{value}</p>
          {hint && <p className="mt-1 text-xs text-muted-foreground">{hint}</p>}
        </div>
        <div className={cn("rounded-xl p-2", iconMap[tone])}>{icon}</div>
      </div>
    </div>
  );
};

const healthTone = (score: number) => {
  if (score >= 85) return "bg-success text-white";
  if (score >= 60) return "bg-warning text-black";
  if (score >= 30) return "bg-destructive text-white";
  return "bg-slate-800 text-white";
};

export default function OperationsCenter() {
  const [search, setSearch] = useState("");
  const [province,setProvince]=useState("");
  const [district,setDistrict]=useState("");
  const [mapSearch,setMapSearch]=useState("");
  const [channelFilter,setChannelFilter] = useState("all");
  const [view,setView] = useState<"map"|"backups"|"channels"|"exports">("map");
  const [diagnosticChannel,setDiagnosticChannel] = useState<string|null>(null);
  const aiDiagnosis = useQuery({queryKey:["channel-ai",diagnosticChannel],queryFn:async()=>(await api.get("/operations/channel-ai",{params:{channel:diagnosticChannel},timeout:150000})).data,enabled:false,retry:false,staleTime:0,gcTime:0});
  const diagnosis = useQuery({queryKey:["channel-diagnosis",diagnosticChannel],queryFn:async()=>(await api.get("/operations/channel-diagnosis",{params:{channel:diagnosticChannel}})).data,enabled:!!diagnosticChannel,retry:false,staleTime:0});
  const [exporting,setExporting] = useState<string|null>(null);
  const [exportError,setExportError] = useState("");
  const [selectedExport,setSelectedExport] = useState<any>(null);
  const [username,setUsername] = useState("");
  const [password,setPassword] = useState("");
  const [ready,setReady] = useState<Record<string,string>>({});
  async function prepareExport() {
    const c=selectedExport;
    setSelectedExport(null);setExporting(c.id);setExportError("");
    const credentials={username,password};
    setPassword("");
    try {
      const r=await api.post("/backups/export",credentials,{params:{center_id:c.id},timeout:750000});
      setReady(old=>({...old,[c.id]:r.data.export_id}));
    } catch(e:any) {setExportError(typeof e?.response?.data?.detail==="string"?e.response.data.detail:"Export request failed. Check server logs.");}
    finally {setExporting(null);}
  }
  async function saveFile(path:string,name:string) {
    if (window.location.protocol !== "https:") throw new Error("HTTPS required");
    const r=await api.get(path,{responseType:"blob",timeout:750000});
    const url=URL.createObjectURL(r.data);
    const a=document.createElement("a");a.href=url;a.download=name;document.body.appendChild(a);a.click();a.remove();
    setTimeout(()=>URL.revokeObjectURL(url),60000);
  }
  async function downloadExport(c:any) {
    if (window.location.protocol !== "https:") {setExportError("HTTPS is required before exporting confidential data.");return;}
    if (!ready[c.id]) {setSelectedExport(c);return;}
    setExporting(c.id);
    try {await saveFile("/backups/export/"+ready[c.id],c.database_name+".sql.zst");setReady(old=>{const next={...old};delete next[c.id];return next;});}
    catch {setExportError("Download failed or export expired.");setReady(old=>{const next={...old};delete next[c.id];return next;});}
    finally {setExporting(null);}
  }
  const [kind,setKind] = useState<"hourly"|"nightly">("hourly");
  const scan = useQuery({
    queryKey: ["all-replication-channels"],
    queryFn: async () => (await api.get("/operations/channels")).data,
    enabled: false, retry: false,
  });
  const channels: any[] = scan.data?.channels ?? [];
  const visible = channels.filter(c => [c.channel_name,c.source_host,c.io_thread,c.sql_thread].join(" ").toLowerCase().includes(search.toLowerCase()) && (channelFilter==="all" || (channelFilter==="running" && c.io_thread==="ON" && c.sql_thread==="ON") || (channelFilter==="issues" && (c.io_thread!=="ON" || c.sql_thread!=="ON")) || (channelFilter==="registered" && c.registered)));
  const inventory = useQuery({
    queryKey: ["backup-inventory"],
    queryFn: async () => (await api.get("/backups/inventory")).data,
    retry: false, refetchInterval: 60000,
  });
  const { data: summary } = useQuery<OperationsSummary>({
    queryKey: ["operations", "summary"],
    queryFn: async () => (await fetchOperationsSummary()).data,
    ...LIVE_QUERY_OPTIONS,
  });

  const { data: points = [] } = useQuery<CenterMapPoint[]>({
    queryKey: ["operations", "map"],
    queryFn: async () => (await fetchOperationsMap()).data,
    ...LIVE_QUERY_OPTIONS,
  });

  const { data: centers = [] } = useQuery<CenterLive[]>({
    queryKey: ["centers", "live-ops"],
    queryFn: async () => (await fetchCentersLive()).data,
    ...LIVE_QUERY_OPTIONS,
  });

  const s = summary || ({} as OperationsSummary);

  const scored = [...centers]
    .map((c) => ({ ...c, score: Number(c.health_score ?? 0) }))
    .sort((a, b) => a.score - b.score);
  const worst = scored.filter(c=>c.status !== "online" && (!province||regionKey(c.province)===regionKey(province)||PROVINCES_DISTRICTS[province as keyof typeof PROVINCES_DISTRICTS]?.some(x=>regionKey(x)===regionKey(c.district))) && (!district||regionKey(c.district)===regionKey(district)) && c.name.toLowerCase().includes(mapSearch.toLowerCase())).slice(0, 6);

  const provinces=Object.keys(PROVINCES_DISTRICTS).sort();
  const districts=(province?PROVINCES_DISTRICTS[province as keyof typeof PROVINCES_DISTRICTS]??[]:Object.values(PROVINCES_DISTRICTS).flat()).slice().sort();
  const regionPoints=points.filter(p=>(!province||regionKey(p.province)===regionKey(province)||PROVINCES_DISTRICTS[province as keyof typeof PROVINCES_DISTRICTS]?.some(x=>regionKey(x)===regionKey(p.district)))&&(!district||regionKey(p.district)===regionKey(district))&&p.name.toLowerCase().includes(mapSearch.toLowerCase())).sort((a,b)=>String(a.province??"").localeCompare(String(b.province??""))||String(a.district??"").localeCompare(String(b.district??""))||a.name.localeCompare(b.name));
  const withCoords = regionPoints.filter(p=>p.latitude!=null&&p.longitude!=null&&Number.isFinite(Number(p.latitude))&&Number.isFinite(Number(p.longitude))&&Number(p.latitude)>=-3&&Number(p.latitude)<=-1&&Number(p.longitude)>=28&&Number(p.longitude)<=31).length;

  return (
    <DashboardLayout>
      <div className="space-y-6">
        {selectedExport && <div className="fixed inset-0 z-50 grid place-items-center bg-black/40 backdrop-blur-sm p-4"><form className="w-full max-w-md rounded-2xl border border-white/30 bg-background/90 backdrop-blur-xl shadow-2xl p-6 space-y-4" onSubmit={e=>{e.preventDefault();prepareExport();}}><h2 className="text-lg font-semibold">Authorize database export</h2><p className="text-sm text-muted-foreground">{selectedExport.database_name} · confidential health data. Confirm your dashboard administrator credentials.</p><label className="block text-sm">Username<input required autoComplete="username" className="block w-full rounded-lg border bg-background/70 p-2" value={username} onChange={e=>setUsername(e.target.value)}/></label><label className="block text-sm">Password<input required type="password" autoComplete="current-password" className="block w-full rounded-lg border bg-background/70 p-2" value={password} onChange={e=>setPassword(e.target.value)}/></label><div className="flex gap-2"><button className="rounded-lg bg-primary text-primary-foreground px-4 py-2" type="submit">Authorize & export</button><button type="button" className="rounded-lg border px-4 py-2" onClick={()=>{setSelectedExport(null);setPassword("");}}>Cancel</button></div></form></div>}
        <PageHeader
          title="Operations Center"
          subtitle="Single pane of glass — fleet status, replication threads, alerts, and health map."
        />

        <div className="flex flex-wrap gap-2 rounded-xl border bg-card p-2">
          {(["map","backups","channels","exports"] as const).map(v=><button key={v} className={cn("rounded-lg px-4 py-2 text-sm font-semibold",view===v?"bg-primary text-primary-foreground":"hover:bg-muted")} onClick={()=>setView(v)}>{v==="map"?"Rwanda health centers":v==="backups"?"Backup management":v==="exports"?"Database exports":"Replication channels"}</button>)}
        </div>
        {view==="channels" && <Card className="rounded-2xl shadow-sm">
          <CardHeader><CardTitle className="flex items-center gap-2"><Database className="h-5 w-5 text-primary"/> Replication channel inventory</CardTitle><p className="text-sm text-muted-foreground">Live MySQL receiver and applier states across all configured channels.</p></CardHeader>
          <CardContent className="space-y-4">
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <Stat title="Total channels" value={scan.data?channels.length:"—"} icon={<Database className="h-5 w-5"/>}/>
              <Stat title="Both threads ON" value={scan.data?channels.filter(c=>c.io_thread==="ON"&&c.sql_thread==="ON").length:"—"} tone="success" icon={<CheckCircle2 className="h-5 w-5"/>}/>
              <Stat title="IO connecting" value={scan.data?channels.filter(c=>c.io_thread==="CONNECTING").length:"—"} tone="warning" icon={<Activity className="h-5 w-5"/>}/>
              <Stat title="SQL stopped" value={scan.data?channels.filter(c=>c.sql_thread==="OFF").length:"—"} tone="danger" icon={<XCircle className="h-5 w-5"/>}/>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button className="rounded-lg bg-primary px-4 py-2 text-sm font-semibold text-primary-foreground disabled:opacity-60" disabled={scan.isFetching} onClick={()=>scan.refetch()}>{scan.isFetching?"Checking…":"Check All Channels"}</button>
              <input className="min-w-[240px] flex-1 rounded-lg border bg-background px-3 py-2 text-sm" placeholder="Search channel, source IP or status" value={search} onChange={e=>setSearch(e.target.value)}/>
              <select className="rounded-lg border bg-background px-3 py-2 text-sm" value={channelFilter} onChange={e=>setChannelFilter(e.target.value)}><option value="all">All channels</option><option value="running">Both threads ON</option><option value="issues">Needs attention</option><option value="registered">Registered only</option></select>
            </div>
            {scan.isError && <p className="rounded-lg bg-destructive/10 p-3 text-sm text-destructive">Inspection failed. Verify monitoring account permissions.</p>}
            {scan.data && <div className="flex flex-wrap justify-between gap-2 text-xs text-muted-foreground"><span>Showing {visible.length} of {channels.length} channels</span><span>Last checked: {new Date(scan.data.checked_at).toLocaleString("en-GB",{timeZone:"Africa/Kigali"})} CAT</span></div>}
            <div className="overflow-auto rounded-xl border max-h-[640px]"><table className="w-full text-sm"><thead className="sticky top-0 z-10 bg-muted"><tr>{["Channel / source","IO thread","SQL thread","Registration","Diagnosis / errors","Action"].map(h=><th key={h} className="whitespace-nowrap p-3 text-left font-semibold">{h}</th>)}</tr></thead><tbody>{visible.map(c=><tr key={c.channel_name} className="border-t align-top hover:bg-muted/30"><td className="p-3"><div className="font-semibold">{c.channel_name}</div><div className="font-mono text-xs text-muted-foreground">{c.source_host}:{c.source_port}</div></td>{[c.io_thread,c.sql_thread].map((v,i)=><td key={i} className="p-3"><span className={cn("inline-flex rounded-full px-2 py-1 text-xs font-semibold",v==="ON"?"bg-success/10 text-success":v==="OFF"?"bg-destructive/10 text-destructive":"bg-warning/10 text-warning")}>{v??"Unknown"}</span></td>)}<td className="p-3 text-xs">{c.registered?"Registered":"Not registered"}</td><td className="p-3 max-w-md"><p className="text-xs">{c.diagnosis}</p>{c.io_error&&<details className="mt-1 text-xs text-muted-foreground"><summary className="cursor-pointer text-warning">View IO error</summary><p className="mt-2 break-words font-mono">{c.io_error}</p></details>}</td><td className="p-3">{c.center_id?<Link className="inline-flex rounded-md border px-3 py-1.5 text-xs font-semibold text-primary hover:bg-muted" to={`/monitoring?center=${c.center_id}`}>Monitoring</Link>:<Link className="inline-flex rounded-md bg-primary px-3 py-1.5 text-xs font-semibold text-primary-foreground" to={"/health-centers/register?channel="+encodeURIComponent(c.channel_name)}>Register</Link>}{(c.io_thread!=="ON"||c.sql_thread!=="ON")&&<button title="Run full diagnosis" className="mt-2 flex items-center gap-1 rounded-md border px-3 py-1.5 text-xs text-warning" onClick={()=>setDiagnosticChannel(c.channel_name)}><Activity className="h-4 w-4"/> Diagnose</button>}</td></tr>)}</tbody></table></div>
            {!visible.length && <p className="py-4 text-center text-sm text-muted-foreground">{scan.data?"No matching channels":"Run Check All Channels to load live results."}</p>}
          </CardContent>
        </Card>}
        {diagnosticChannel && <div role="dialog" aria-modal="true" className="fixed inset-0 z-50 grid place-items-center bg-slate-950/60 backdrop-blur-md p-4">
          <Card className="w-full max-w-6xl max-h-[94vh] overflow-auto rounded-2xl shadow-2xl">
            <div className="sticky top-0 z-10 bg-slate-900 text-white px-6 py-5 flex items-start justify-between gap-4"><div><p className="text-xs uppercase tracking-widest text-teal-300">Medisoft · Replication intelligence</p><h2 className="mt-2 text-2xl font-bold">{diagnosticChannel}</h2><p className="mt-1 text-sm text-slate-300">Live evidence, connectivity and recovery guidance</p></div><button className="rounded-lg border border-white/30 px-4 py-2 text-sm" onClick={()=>setDiagnosticChannel(null)}>Close</button></div>
            <CardContent className="space-y-5 p-6">
              {diagnosis.isFetching&&<div className="rounded-xl border p-4 flex items-center gap-3"><span className="h-5 w-5 rounded-full border-2 border-primary border-r-transparent animate-spin"/>Collecting MySQL replica status and network evidence…</div>}
              {diagnosis.isError&&<p className="rounded-xl bg-destructive/10 p-4 text-destructive">Diagnostic request failed. Check the backend logs.</p>}
              {diagnosis.data&&(()=>{
                const d=diagnosis.data;const a=d.analysis;const f=d.snapshot?.fields??{};
                return <>
                  <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
                    {[["IO receiver",d.io_thread],["SQL applier",d.sql_thread],["Measured lag",d.seconds_behind==null?"Unknown":d.seconds_behind+" s"],["Evidence confidence",a?.confidence??"Unknown"]].map(([k,v])=><div key={k} className="rounded-xl border bg-muted/20 p-4"><p className="text-xs uppercase tracking-wide text-muted-foreground">{k}</p><p className="mt-2 text-xl font-bold capitalize">{v??"Unknown"}</p></div>)}
                  </div>
                  <div className="grid lg:grid-cols-2 gap-4">
                    <section className="rounded-xl border p-4 space-y-3"><h3 className="font-semibold flex items-center gap-2"><Activity className="h-5 w-5 text-primary"/> Connectivity evidence</h3>{d.checks.map((x:any)=><div key={x.label} className="border-b last:border-0 pb-2"><div className="flex justify-between gap-2"><strong className="text-sm">{x.label}</strong><span className={cn("rounded-full px-2 py-0.5 text-xs font-medium",x.state==="online"?"bg-success/10 text-success":"bg-warning/10 text-warning")}>{x.state}</span></div><p className="mt-1 text-xs text-muted-foreground">{x.detail}</p></div>)}</section>
                    <section className="space-y-3"><div className="rounded-xl border border-primary/30 bg-primary/5 p-4"><p className="text-xs uppercase tracking-wide text-primary font-semibold">{a?.engine??"Evidence-based analysis"}</p><h3 className="mt-2 text-lg font-semibold">Probable cause</h3><p className="mt-2 text-sm leading-relaxed">{d.reason}</p></div><div className="rounded-xl border p-4"><h3 className="font-semibold">Recommended recovery plan</h3><ol className="mt-3 list-decimal pl-5 space-y-2 text-sm">{(a?.actions??[d.solution]).map((x:string,i:number)=><li key={i}>{x}</li>)}</ol></div>{a?.limitations?.length>0&&<div className="rounded-xl border bg-muted/20 p-4"><h3 className="font-semibold text-sm">Evidence limitations</h3>{a.limitations.map((x:string)=><p key={x} className="mt-1 text-xs text-muted-foreground">{x}</p>)}</div>}</section>
                  </div>
                  <section className="rounded-xl border border-primary/30 bg-primary/5 p-4 space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-3"><div><h3 className="font-semibold">Medisoft AI · Qwen 2.5 3B</h3><p className="text-xs text-muted-foreground">Local advisory analysis of sanitized diagnostic evidence</p></div><button className="rounded-lg bg-primary text-primary-foreground px-4 py-2 text-sm font-semibold disabled:opacity-50" disabled={aiDiagnosis.isFetching||diagnosis.isFetching} onClick={()=>aiDiagnosis.refetch()}>{aiDiagnosis.isFetching?<span className="inline-flex items-center gap-2"><span className="h-4 w-4 rounded-full border-2 border-current border-r-transparent animate-spin"/>Analyzing…</span>:"Analyze with AI"}</button></div>
                    {aiDiagnosis.isError&&<p className="text-sm text-warning">AI unavailable. The evidence-based diagnosis remains available.</p>}
                    {!aiDiagnosis.isFetching&&aiDiagnosis.data?.status==="ready"&&<div className="whitespace-pre-wrap rounded-lg bg-card border p-4 text-sm leading-relaxed">{aiDiagnosis.data.analysis}<p className="mt-3 text-xs text-muted-foreground">AI-generated advice; verify against MySQL evidence before acting.</p></div>}
                    {!aiDiagnosis.isFetching&&aiDiagnosis.data&&aiDiagnosis.data.status!=="ready"&&<p className="text-sm text-muted-foreground">AI {aiDiagnosis.data.status}. Check local Ollama configuration or retry later.</p>}
                  </section>
                  <section className="rounded-xl border overflow-hidden"><div className="bg-slate-900 text-slate-100 p-4"><h3 className="font-semibold">MySQL replica status</h3><p className="mt-2 font-mono text-xs break-all">SHOW REPLICA STATUS FOR CHANNEL '{diagnosticChannel}'\\G</p></div>{d.snapshot?.status!=="available"?<p className="p-4 text-sm text-warning">{d.snapshot?.reason??"Replica status unavailable"}</p>:<div className="max-h-80 overflow-auto"><table className="w-full text-sm"><thead className="sticky top-0 bg-muted"><tr><th className="p-3 text-left">MySQL field</th><th className="p-3 text-left">Observed value</th></tr></thead><tbody>{Object.entries(f).map(([k,v])=><tr key={k} className="border-t align-top"><td className="p-3 font-mono text-xs">{k}</td><td className="p-3 break-all text-xs">{v==null?"Unknown":String(v)||"—"}</td></tr>)}</tbody></table></div>}</section>
                  <div className="grid gap-3 md:grid-cols-2">{[["Last IO error",d.io_error],["Last SQL error",d.sql_error]].map(([k,v])=><div key={k} className="rounded-xl border p-4"><h3 className="font-semibold text-sm">{k}</h3><p className="mt-2 break-words font-mono text-xs">{v||"No error reported / unavailable"}</p></div>)}</div>
                  <p className="text-xs text-muted-foreground">Checked {new Date(d.checked_at).toLocaleString("en-GB",{timeZone:"Africa/Kigali"})} CAT · Read-only · No automatic replication changes</p>
                </>;
              })()}
              <button className="rounded-lg bg-primary text-primary-foreground px-4 py-2 text-sm font-semibold" disabled={diagnosis.isFetching} onClick={()=>{diagnosis.refetch();scan.refetch();}}>Run checks again</button>
            </CardContent>
          </Card>
        </div>}
        {view==="exports" && <Card><CardHeader><CardTitle>Database extraction & downloads</CardTitle><p className="text-sm text-muted-foreground">Prepare a verified compressed SQL archive of a registered database.</p></CardHeader><CardContent className="space-y-4">
          {window.location.protocol!=="https:"&&<p className="rounded-lg border p-3 text-sm text-warning">HTTPS required. Open the secured dashboard before entering credentials or downloading clinic data.</p>}
          {!inventory.data?.export_enabled&&<p className="rounded-lg border p-3 text-sm text-warning">Exports are disabled or configuration unavailable. Configure the dedicated export account and ENABLE_DATABASE_EXPORTS=true.</p>}
          {exportError&&<p className="text-destructive">{exportError}</p>}
          {inventory.isError&&<p className="text-destructive">Cannot load registered databases.</p>}
          <div className="overflow-x-auto rounded-xl border"><table className="w-full text-sm"><thead className="bg-muted"><tr>{["Facility","Database","Export state","Action"].map(h=><th key={h} className="p-3 text-left">{h}</th>)}</tr></thead><tbody>{(inventory.data?.centers??[]).map((c:any)=><tr key={c.id} className="border-t"><td className="p-3 font-semibold">{c.name}</td><td className="p-3 font-mono text-xs">{c.database_name}</td><td className="p-3">{exporting===c.id?"Processing…":ready[c.id]?"Ready to download":"Not prepared"}</td><td className="p-3"><button className="rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground disabled:opacity-50" disabled={!inventory.data?.export_enabled||exporting!==null||window.location.protocol!=="https:"} onClick={()=>downloadExport(c)}>{exporting===c.id?<span className="inline-flex items-center gap-2"><span className="animate-spin rounded-full border-2 border-current border-r-transparent h-3 w-3"/>{ready[c.id]?"Downloading…":"Exporting…"}</span>:ready[c.id]?"Download export":"Export database"}</button></td></tr>)}</tbody></table></div>
        </CardContent></Card>}
        {view==="backups" && <Card>
          <CardHeader><CardTitle>Backup management</CardTitle></CardHeader>
          <CardContent className="space-y-4">
            <div className="flex flex-wrap items-center gap-3">
              <select className="rounded-lg border bg-background px-4 py-2" value={kind} onChange={e=>setKind(e.target.value as "hourly"|"nightly")}><option value="hourly">Hourly backups</option><option value="nightly">Nightly backups</option></select>
              <button className="rounded-lg border px-4 py-2" onClick={()=>inventory.refetch()}>Refresh</button>
              <span className="text-sm text-muted-foreground">{kind==="nightly"?"Schedule: "+(inventory.data?.nightly_schedule ?? "—")+" CAT · "+(inventory.data?.nightly_enabled?"Configured":"Disabled"):"Expected every 60 minutes"}</span>
            </div>
            {exportError && <p className="text-destructive">{exportError}</p>}
            {inventory.isError && <p className="text-destructive">Inventory unavailable.</p>}
            <div className="overflow-x-auto rounded-lg border"><table className="w-full text-sm"><thead className="bg-muted/70"><tr>{["Health center","Database","Status","Latest file","Size","Age","Actions"].map(h=><th key={h} className="p-3 text-left font-semibold whitespace-nowrap">{h}</th>)}</tr></thead><tbody>{(inventory.data?.centers ?? []).map((c:any)=>{const b=c[kind];return <tr key={c.id} className="border-t hover:bg-muted/30"><td className="p-3 font-semibold">{c.name}</td><td className="p-3 font-mono text-xs">{c.database_name}</td><td className="p-3">{b?.status==="found_unverified"?(b.age_minutes>(kind==="hourly"?90:1500)?"Stale · unverified":"Found · unverified"):b?.status==="unavailable"?"Access unavailable":b?.status==="missing"?"Missing":"Unknown"}</td><td className="p-3 text-xs">{b?.filename??"—"}</td><td className="p-3 whitespace-nowrap">{b?.size_mb==null?"—":b.size_mb+" MB"}</td><td className="p-3 whitespace-nowrap">{b?.age_minutes==null?"—":b.age_minutes<60?Math.round(b.age_minutes)+" min":(b.age_minutes/60).toFixed(1)+" h"}</td><td className="p-3"><Link className="text-primary underline" to={`/monitoring?center=${c.id}`}>Monitoring</Link><div className="mt-2"><button className="rounded-md border px-3 py-1 text-xs font-semibold disabled:opacity-50" disabled={!inventory.data?.export_enabled || exporting!==null || window.location.protocol!=="https:"} onClick={()=>downloadExport(c)}>{exporting===c.id?<span className="inline-flex items-center gap-2"><span className="h-3 w-3 rounded-full border-2 border-current border-r-transparent animate-spin"/>{ready[c.id]?"Downloading…":"Exporting…"}</span>:ready[c.id]?"Download export":"Export database"}</button>{b?.filename && <button className="ml-2 rounded-md border px-3 py-1 text-xs" disabled={window.location.protocol!=="https:"} onClick={()=>saveFile("/backups/download/"+c.id+"/"+kind,b.filename).catch(()=>setExportError("Backup download failed; verify file permissions."))}>Download backup</button>}</div></td></tr>})}</tbody></table></div>
            <p className="text-xs text-muted-foreground">File discovery is not restore verification. Database extraction requires a configured export worker.</p>
          </CardContent>
        </Card>}
        {view==="map" && <>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <Stat title="Total centers" value={s.total_centers ?? 0} icon={<Building2 className="h-5 w-5" />} />
          <Stat title="Online" value={s.online ?? 0} tone="success" icon={<Wifi className="h-5 w-5" />} />
          <Stat title="Offline" value={s.offline ?? 0} tone="danger" icon={<WifiOff className="h-5 w-5" />} />
          <Stat title="Databases monitored" value={s.databases_monitored ?? 0} icon={<Database className="h-5 w-5" />} />

          <Stat title="SQL running" value={s.sql_running ?? 0} tone="success" icon={<CheckCircle2 className="h-5 w-5" />} />
          <Stat title="SQL failed" value={s.sql_failed ?? 0} tone="danger" icon={<XCircle className="h-5 w-5" />} />
          <Stat title="IO running" value={s.io_running ?? 0} tone="success" icon={<CheckCircle2 className="h-5 w-5" />} />
          <Stat title="IO failed" value={s.io_failed ?? 0} tone="danger" icon={<XCircle className="h-5 w-5" />} />

          <Stat title="Alerts today" value={s.alerts_today ?? 0} tone="warning" icon={<Bell className="h-5 w-5" />} />
          <Stat title="Critical open" value={s.critical_open ?? 0} tone="danger" icon={<ShieldAlert className="h-5 w-5" />} />
          <Stat title="Avg replication lag" value={s.avg_replication_lag_seconds == null ? "Unknown" : `${s.avg_replication_lag_seconds}s`} icon={<Timer className="h-5 w-5" />} />
          <Stat
            title="Fleet health (avg)"
            value={
              "Not verified"
            }
            icon={<Activity className="h-5 w-5" />}
          />
        </div>

        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle className="text-base">Rwanda health map</CardTitle>
            <span className="text-xs text-muted-foreground">
              {withCoords}/{regionPoints.length} centers geolocated
            </span>
          </CardHeader>
          <CardContent>
            <div className="mb-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <label className="text-xs font-semibold">Province<select className="mt-1 block w-full rounded-lg border bg-background p-2 text-sm" value={province} onChange={e=>{setProvince(e.target.value);setDistrict("");}}><option value="">All provinces</option>{provinces.map(p=><option key={p} value={p}>{p}</option>)}</select></label>
              <label className="text-xs font-semibold">District<select className="mt-1 block w-full rounded-lg border bg-background p-2 text-sm" value={district} onChange={e=>setDistrict(e.target.value)}><option value="">All districts</option>{districts.map(d=><option key={d} value={d}>{d}</option>)}</select></label>
              <label className="text-xs font-semibold">Health center<input className="mt-1 block w-full rounded-lg border bg-background p-2 text-sm" value={mapSearch} onChange={e=>setMapSearch(e.target.value)} placeholder="Search by name"/></label>
              <button className="self-end rounded-lg border p-2 text-sm" onClick={()=>{setProvince("");setDistrict("");setMapSearch("");}}>Reset filters</button>
            </div>
            <div className="grid gap-4 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
              <RwandaMap points={regionPoints} province={province} district={district} height={520}/>
              <div className="rounded-xl border overflow-auto max-h-[520px]"><div className="sticky top-0 bg-muted p-3 font-semibold text-sm">{regionPoints.length} facilities · {district||province||"Rwanda"}</div>{regionPoints.map(p=><div key={p.id} className="border-t p-3"><div className="flex justify-between gap-2"><Link to={"/health-centers/"+p.id} className="font-semibold text-sm hover:underline">{p.name}</Link><span className="text-xs capitalize">{p.health_status}</span></div><p className="text-xs text-muted-foreground">{p.province} · {p.district}</p><p className="mt-1 text-xs">IO {p.io_running??"?"} · SQL {p.sql_running??"?"} · Lag {p.seconds_behind==null?"Unknown":p.seconds_behind+"s"}</p><Link className="text-xs text-primary underline" to={"/monitoring?center="+p.id}>Monitoring</Link></div>)}{!regionPoints.length&&<p className="p-4 text-sm text-muted-foreground">No registered facilities match.</p>}</div>
            </div>
            {withCoords === 0 && (
              <p className="mt-3 text-sm text-muted-foreground">
                No valid coordinates in the selected results. Add coordinates in{" "}
                <Link className="underline" to="/health-centers/register">Register Health Center</Link>{" "}
                or edit an existing center.
              </p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Facilities requiring attention</CardTitle>
          </CardHeader>
          <CardContent>
            {worst.length === 0 ? (
              <p className="text-sm text-muted-foreground">No health centers yet.</p>
            ) : (
              <ul className="divide-y">
                {worst.map((c) => (
                  <li key={c.center_id} className="flex items-center justify-between gap-4 py-3">
                    <div className="min-w-0 flex-1">
                      <Link to={`/health-centers/${c.center_id}`} className="font-medium hover:underline">
                        {c.name}
                      </Link>
                      <p className="truncate text-xs text-muted-foreground">
                        {c.district || "—"} · IO {c.replica_io || "?"} · SQL {c.replica_sql || "?"} · lag {c.seconds_behind ?? "?"}s
                      </p>
                    </div>
                    <div className="w-48">
                      <Progress value={c.score} className="h-2" />
                    </div>
                    <span className={cn("min-w-[3.5rem] rounded-md px-2 py-1 text-center text-xs font-semibold", healthTone(c.score))}>
                      {c.health_score ?? "—"}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
        </>}
      </div>
    </DashboardLayout>
  );
}
