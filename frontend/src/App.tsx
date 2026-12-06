import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { Loader2 } from "lucide-react";
import { useAuth } from "@/context/auth";
import AppLayout from "@/components/layout/AppLayout";
import LoginPage from "@/pages/Login";

const Dashboard = lazy(() => import("@/pages/Dashboard"));
const Playground = lazy(() => import("@/pages/Playground"));
const Comparison = lazy(() => import("@/pages/Comparison"));
const EcoAnalytics = lazy(() => import("@/pages/EcoAnalytics"));
const QualityPage = lazy(() => import("@/pages/Quality"));
const History = lazy(() => import("@/pages/History"));
const Settings = lazy(() => import("@/pages/Settings"));

function FullScreenLoader() {
  return (
    <div className="flex h-dvh items-center justify-center text-muted-foreground">
      <Loader2 className="size-5 animate-spin" />
    </div>
  );
}

export default function App() {
  const { user, loading } = useAuth();
  if (loading) return <FullScreenLoader />;
  if (!user) {
    return (
      <Routes>
        <Route path="*" element={<LoginPage />} />
      </Routes>
    );
  }
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<Navigate to="/playground" replace />} />
        {[
          ["dashboard", Dashboard], ["playground", Playground], ["comparison", Comparison],
          ["eco", EcoAnalytics], ["quality", QualityPage], ["history", History], ["settings", Settings],
        ].map(([path, Page]) => {
          const C = Page as React.ComponentType;
          return (
            <Route key={path as string} path={path as string} element={
              <Suspense fallback={<div className="p-10 text-muted-foreground"><Loader2 className="size-5 animate-spin" /></div>}>
                <C />
              </Suspense>
            } />
          );
        })}
        <Route path="*" element={<Navigate to="/playground" replace />} />
      </Route>
    </Routes>
  );
}
