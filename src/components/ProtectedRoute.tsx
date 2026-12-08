import { Navigate, useLocation } from "react-router-dom";
import { ReactNode } from "react";
import { useAuth } from "@/hooks/use-auth";

export function ProtectedRoute({ children }: { children: ReactNode }) {
  const { isAuthenticated, user } = useAuth();
  const {pathname} = useLocation();

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  if (!user) return <Navigate to="/login" replace />;
  if (user.role==="admin_pending") return pathname==="/change-password"?<>{children}</>:<Navigate to="/change-password" replace />;
  const security=["/superadmin","/users","/settings"].includes(pathname);
  if (user.role==="superadmin" && !security && pathname!=="/audit-logs") return <Navigate to="/superadmin" replace />;
  if (user.role==="admin" && security) return <Navigate to="/dashboard" replace />;
  if (user.role!=="admin" && user.role!=="superadmin") return <Navigate to="/login" replace />;
  return <>{children}</>;
}