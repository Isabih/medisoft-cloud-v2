import {useEffect,useState} from "react";
import {DashboardLayout} from "@/components/DashboardLayout";
import {PageHeader} from "@/components/DashboardWidgets";
import {Button} from "@/components/ui/button";
import {ExternalLink,RefreshCw} from "lucide-react";

const base="/grafana-ui";
const dashboard=base+"/d/medicloud-intelligence/medicloud-national-replication-intelligence";
export default function GrafanaPage(){
 const [status,setStatus]=useState("Checking");
 const [revision,setRevision]=useState(0);
 useEffect(()=>{
  const controller=new AbortController();
  setStatus("Checking");
  const timeout=window.setTimeout(()=>controller.abort(),10000);
  fetch(base+"/api/health",{credentials:"same-origin",cache:"no-store",signal:controller.signal})
   .then(async r=>{if(!r.ok||!r.headers.get("content-type")?.includes("application/json"))throw Error("Unexpected response");const data=await r.json();if(data.database!=="ok")throw Error("Unhealthy");setStatus("Grafana reachable");})
   .catch(()=>{if(!controller.signal.aborted)setStatus("Grafana unavailable");else setStatus("Health check timed out");})
   .finally(()=>clearTimeout(timeout));
  return ()=>{clearTimeout(timeout);controller.abort();};
 },[revision]);
 return <DashboardLayout>
 <PageHeader title="Grafana Intelligence" subtitle="National replication overview, channel performance and verified resource observations">
 <div className="flex flex-wrap gap-2"><Button variant="outline" onClick={()=>setRevision(v=>v+1)}><RefreshCw className="mr-2 h-4 w-4"/>Reload and test</Button><Button asChild><a href={dashboard} target="_blank" rel="noopener noreferrer"><ExternalLink className="mr-2 h-4 w-4"/>Open Grafana</a></Button></div>
 </PageHeader>
 <p role="status" className="my-3 text-sm">{status}. Grafana requires its own authenticated session. <a className="underline" href={base+"/login"} target="_blank" rel="noopener noreferrer">Sign in to Grafana</a> and reload if needed.</p>
 <div className="overflow-hidden rounded-xl border bg-card"><iframe key={revision} src={dashboard+"?kiosk&theme=dark&from=now-15m&to=now&refresh=30s"} title="National Replication Intelligence" className="h-[82vh] w-full border-0"/></div>
 <p className="mt-2 text-xs text-muted-foreground">Use the dashboard channel selector for individual facilities. Missing data is not zero. No anonymous access is required.</p>
 </DashboardLayout>;
}
