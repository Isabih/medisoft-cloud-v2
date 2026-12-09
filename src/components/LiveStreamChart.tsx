import {Card,CardContent,CardHeader,CardTitle} from "@/components/ui/card";
import {Zap,Info} from "lucide-react";
export function LiveStreamChart(){
 return <Card><CardHeader className="pb-2"><CardTitle className="flex items-center gap-2 text-sm"><Zap className="h-4 w-4 text-primary"/>Live Data Stream (rows/sec)</CardTitle></CardHeader><CardContent><div className="rounded-xl border border-dashed p-6 text-center space-y-2"><Info className="h-5 w-5 mx-auto text-muted-foreground"/><p className="font-medium text-sm">Replication row throughput not measured</p><p className="text-xs text-muted-foreground">The authenticated WebSocket stream is currently disabled. Heartbeats and estimated table counts cannot establish replicated rows per second. A measured replication counter is required.</p></div></CardContent></Card>;
}
