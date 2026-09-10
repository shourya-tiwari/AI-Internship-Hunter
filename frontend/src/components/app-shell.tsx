"use client";

import {
  Activity,
  Bell,
  Briefcase,
  Building2,
  FileText,
  LayoutDashboard,
  Mail,
  MessagesSquare,
  Plug,
  Radar,
  Send,
  ServerCog,
  Users,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { useAuth } from "@/lib/auth";

const NAV = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/companies", label: "Companies", icon: Building2 },
  { href: "/contacts", label: "Contacts", icon: Users },
  { href: "/jobs", label: "Jobs", icon: Briefcase },
  { href: "/discovery", label: "Discovery", icon: Radar },
  { href: "/outreach", label: "Outreach", icon: Mail },
  { href: "/queue", label: "Send queue", icon: Send },
  { href: "/conversations", label: "Conversations", icon: MessagesSquare },
  { href: "/notifications", label: "Notifications", icon: Bell },
  { href: "/activity", label: "Activity", icon: Activity },
  { href: "/reports", label: "Reports", icon: FileText },
  { href: "/resumes", label: "Resumes", icon: FileText },
  { href: "/providers", label: "Providers", icon: Plug },
  { href: "/ops", label: "Operations", icon: ServerCog },
];

export function AppShell({ children }: { children: ReactNode }) {
  const { token, loading, signOut } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (!loading && !token) router.replace("/login");
  }, [loading, token, router]);

  if (loading || !token) {
    return (
      <div className="grid min-h-screen place-items-center text-muted-foreground">Loading…</div>
    );
  }

  return (
    <div className="grid min-h-screen grid-cols-[220px_1fr]">
      <aside className="flex flex-col gap-1 border-r border-border p-4">
        <div className="px-2 pb-4 text-sm font-semibold">AI Internship Hunter</div>
        {NAV.map(({ href, label, icon: Icon }) => {
          const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
          return (
            <Link
              key={href}
              href={href}
              className={`flex items-center gap-2 rounded-md px-2 py-1.5 text-sm ${
                active ? "bg-muted font-medium" : "text-muted-foreground hover:bg-muted"
              }`}
            >
              <Icon size={16} />
              {label}
            </Link>
          );
        })}
        <div className="mt-auto pt-4">
          <Button variant="outline" className="w-full" onClick={() => void signOut()}>
            Sign out
          </Button>
        </div>
      </aside>
      <main className="p-8">{children}</main>
    </div>
  );
}
