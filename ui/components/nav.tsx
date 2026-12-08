"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Download, FileText, Inbox, LayoutDashboard, Settings, Upload } from "lucide-react";

const LINKS = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/upload", label: "Upload", icon: Upload },
  { href: "/documents", label: "Documents", icon: FileText },
  { href: "/review", label: "Review queue", icon: Inbox },
  { href: "/exports", label: "Exports", icon: Download },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function Nav({ queue }: { queue: number | null }) {
  const path = usePathname();
  return (
    <nav aria-label="Main">
      {LINKS.map(({ href, label, icon: Icon }) => {
        const active = href === "/" ? path === "/" : path.startsWith(href);
        return (
          <Link key={href} href={href} className={active ? "active" : undefined} aria-current={active ? "page" : undefined}>
            <Icon size={16} strokeWidth={1.75} aria-hidden />
            <span>{label}</span>
            {href === "/review" && queue ? <span className="count">{queue}</span> : null}
          </Link>
        );
      })}
    </nav>
  );
}
