import { ReactNode } from "react";
import { AppSidebar } from "./AppSidebar";

export function DashboardLayout({ children }: { children: ReactNode }) {
  return (
    <div className="medisoft-shell flex w-full">
      <AppSidebar />
      <main className="medisoft-main flex-1">
        <div className="medisoft-page p-4 lg:p-6">{children}</div>
      </main>
    </div>
  );
}
