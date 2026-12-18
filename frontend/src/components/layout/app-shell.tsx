"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { Menu, Moon, Plus, Sun, Wifi, WifiOff } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Sheet, SheetContent } from "@/components/ui/sheet";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { NAV_ITEMS, PAGE_TITLES } from "./nav-items";

function SidebarNav({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  return (
    <nav className="flex flex-1 flex-col gap-0.5 px-2 py-3">
      {NAV_ITEMS.map((item) => {
        const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
        const Icon = item.icon;
        return (
          <Link
            key={item.href}
            href={item.href}
            onClick={onNavigate}
            className={cn(
              "flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm font-medium transition-colors",
              active
                ? "bg-indigo-50 text-indigo-700"
                : "text-slate-600 hover:bg-slate-100 hover:text-slate-900",
            )}
          >
            <Icon className="size-4 shrink-0 opacity-80" />
            {item.label}
          </Link>
        );
      })}
    </nav>
  );
}

function Brand() {
  return (
    <Link href="/overview" className="flex items-center gap-2 px-3 py-4">
      <span className="flex size-8 items-center justify-center rounded-md bg-indigo-600 text-xs font-bold text-white">
        LP
      </span>
      <div className="leading-tight">
        <div className="text-sm font-semibold text-slate-900">LeadPilot AI</div>
        <div className="text-[11px] text-slate-500">CRM · demo workspace</div>
      </div>
    </Link>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [online, setOnline] = useState<boolean | null>(null);
  const [dark, setDark] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  const title = useMemo(() => {
    if (pathname.startsWith("/leads/")) return "Lead detail";
    return PAGE_TITLES[pathname] || "LeadPilot AI";
  }, [pathname]);

  useEffect(() => {
    let cancelled = false;
    const ping = async () => {
      try {
        await api.health();
        if (!cancelled) setOnline(true);
      } catch {
        if (!cancelled) setOnline(false);
      }
    };
    ping();
    const id = setInterval(ping, 20000);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, []);

  useEffect(() => {
    const root = document.documentElement;
    if (dark) root.classList.add("dark");
    else root.classList.remove("dark");
  }, [dark]);

  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      <aside className="hidden w-60 shrink-0 border-r border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900 md:flex md:flex-col">
        <Brand />
        <div className="px-3">
          <div className="rounded-md border border-amber-200 bg-amber-50 px-2.5 py-2 text-[11px] leading-snug text-amber-900">
            Instagram, messaging and calendar are <strong>simulated</strong>. No real DMs, email or Meet links.
          </div>
        </div>
        <SidebarNav />
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-slate-200 bg-white/95 px-3 backdrop-blur dark:border-slate-800 dark:bg-slate-900/95 sm:px-5">
          <div className="md:hidden">
            <Button variant="ghost" size="icon" onClick={() => setMobileOpen(true)} aria-label="Open menu">
              <Menu className="size-4" />
            </Button>
            <Sheet open={mobileOpen} onOpenChange={setMobileOpen}>
              <SheetContent side="left" className="w-64 p-0">
                <Brand />
                <SidebarNav onNavigate={() => setMobileOpen(false)} />
              </SheetContent>
            </Sheet>
          </div>

          <div className="min-w-0 flex-1">
            <div className="truncate text-sm font-semibold">{title}</div>
            <div className="hidden text-[11px] text-slate-500 sm:block">
              LeadPilot AI · Demo workspace · Phase 6
            </div>
          </div>

          <div
            className={cn(
              "hidden items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium sm:inline-flex",
              online === true && "border-emerald-200 bg-emerald-50 text-emerald-700",
              online === false && "border-red-200 bg-red-50 text-red-700",
              online === null && "border-slate-200 bg-slate-50 text-slate-500",
            )}
          >
            {online === false ? <WifiOff className="size-3.5" /> : <Wifi className="size-3.5" />}
            {online === true ? "Backend online" : online === false ? "Backend offline" : "Checking…"}
          </div>

          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              setDark((d) => !d);
              toast.message(dark ? "Light theme" : "Dark theme");
            }}
          >
            {dark ? <Sun className="size-3.5" /> : <Moon className="size-3.5" />}
          </Button>

          <Button
            size="sm"
            className="bg-indigo-600 text-white hover:bg-indigo-500"
            onClick={() => router.push("/simulator")}
          >
            <Plus className="size-3.5" />
            New Lead
          </Button>
        </header>

        <main className="flex-1 p-3 sm:p-5">{children}</main>
      </div>
    </div>
  );
}
