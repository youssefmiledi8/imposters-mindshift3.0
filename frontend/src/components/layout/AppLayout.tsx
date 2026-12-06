import { useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import {
  BarChart3, Columns2, FlaskConical, History, Leaf, LogOut, Menu, Settings, ShieldCheck, Sparkles, X,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { useAuth } from "@/context/auth";
import { useHealth } from "@/hooks/queries";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";

const NAV = [
  { to: "/dashboard", label: "Dashboard", icon: BarChart3 },
  { to: "/playground", label: "Playground", icon: Sparkles },
  { to: "/comparison", label: "Comparison", icon: Columns2 },
  { to: "/eco", label: "Eco Analytics", icon: Leaf },
  { to: "/quality", label: "Quality Evaluation", icon: ShieldCheck },
  { to: "/history", label: "History", icon: History },
  { to: "/settings", label: "Settings", icon: Settings },
];

function Logo() {
  return (
    <div className="flex items-center gap-2.5 px-2">
      <div className="relative flex size-8 items-center justify-center rounded-lg bg-gradient-to-br from-primary/25 to-violet/25 ring-1 ring-primary/30">
        <FlaskConical className="size-4 text-primary" />
      </div>
      <div className="leading-tight">
        <div className="text-[13px] font-semibold tracking-tight">PromptOptimizer</div>
        <div className="text-[10px] font-medium tracking-[0.18em] text-muted-foreground uppercase">AI</div>
      </div>
    </div>
  );
}

function SystemStatus() {
  const { data, isError } = useHealth();
  const status = isError ? "offline" : data?.compression_model.status ?? "…";
  const color =
    status === "ready" ? "bg-success" : status === "loading" ? "bg-warning animate-pulse" :
    status === "not_loaded" ? "bg-muted-foreground" : "bg-destructive";
  const label =
    status === "ready" ? "LLMLingua-2 ready" : status === "loading" ? "Loading LLMLingua-2…" :
    status === "not_loaded" ? "LLMLingua-2 loads on first use" : status === "offline" ? "API unreachable" :
    "LLMLingua-2 unavailable";
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <div className="flex items-center gap-2 rounded-md border bg-card/60 px-2.5 py-2 text-[11px] text-muted-foreground">
          <span className={cn("size-1.5 rounded-full", color)} />
          <span className="truncate">{label}</span>
        </div>
      </TooltipTrigger>
      <TooltipContent side="right">
        {data ? (
          <div className="space-y-1">
            <div>Compression model: <span className="font-mono">{data.compression_model.model}</span></div>
            {data.compression_model.error && <div className="text-destructive">{data.compression_model.error}</div>}
            <div>Embeddings: {data.embedding_model.status}</div>
            <div>Database: {data.database.ok ? "ok" : "error"}</div>
          </div>
        ) : "Backend health"}
      </TooltipContent>
    </Tooltip>
  );
}

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const { user, logout } = useAuth();
  return (
    <div className="flex h-full flex-col gap-6 px-3 py-5">
      <Logo />
      <nav className="flex flex-1 flex-col gap-0.5">
        {NAV.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            onClick={onNavigate}
            className={({ isActive }) =>
              cn(
                "group relative flex items-center gap-3 rounded-lg px-3 py-2 text-[13px] font-medium text-muted-foreground transition-colors hover:bg-accent/60 hover:text-foreground",
                isActive && "bg-accent text-foreground",
              )
            }
          >
            {({ isActive }) => (
              <>
                {isActive && <span className="absolute inset-y-2 left-0 w-0.5 rounded-full bg-primary" />}
                <Icon className={cn("size-4", isActive ? "text-primary" : "opacity-70")} />
                {label}
              </>
            )}
          </NavLink>
        ))}
      </nav>
      <div className="space-y-3">
        <SystemStatus />
        <div className="flex items-center gap-2 px-1">
          <div className="flex size-7 shrink-0 items-center justify-center rounded-full bg-secondary text-[11px] font-semibold uppercase">
            {user?.email[0]}
          </div>
          <div className="min-w-0 flex-1 truncate text-xs text-muted-foreground">{user?.email}</div>
          <button
            onClick={logout}
            className="rounded-md p-1.5 text-muted-foreground transition-colors hover:bg-accent hover:text-foreground cursor-pointer"
            aria-label="Sign out"
          >
            <LogOut className="size-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
}

export default function AppLayout() {
  const [open, setOpen] = useState(false);
  const location = useLocation();
  const current = NAV.find((n) => location.pathname.startsWith(n.to));
  return (
    <div className="flex min-h-dvh">
      <aside className="sticky top-0 hidden h-dvh w-60 shrink-0 border-r bg-sidebar/80 backdrop-blur lg:block">
        <Sidebar />
      </aside>

      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-black/60" onClick={() => setOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-64 border-r bg-sidebar fade-in">
            <button className="absolute top-5 right-3 p-1 text-muted-foreground cursor-pointer" onClick={() => setOpen(false)} aria-label="Close menu">
              <X className="size-4" />
            </button>
            <Sidebar onNavigate={() => setOpen(false)} />
          </aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-12 items-center gap-3 border-b bg-background/80 px-4 backdrop-blur lg:hidden">
          <button onClick={() => setOpen(true)} className="p-1 text-muted-foreground cursor-pointer" aria-label="Open menu">
            <Menu className="size-5" />
          </button>
          <span className="text-sm font-medium">{current?.label ?? "PromptOptimizer AI"}</span>
        </header>
        <main className="mx-auto w-full max-w-[1400px] flex-1 px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
