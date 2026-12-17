"use client";

import { BriefcaseBusiness, Compass, Search, WandSparkles } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { Separator } from "@/components/ui/separator";
import { ThemeToggle } from "@/components/layout/theme-toggle";
import { cn } from "@/lib/utils";

function isNavigationItemActive(
  pathname: string,
  href: string,
  label: string,
): boolean {
  if (label === "Research") {
    return pathname === href || pathname.startsWith(`${href}/`);
  }
  return pathname === href || pathname.startsWith(`${href}/`);
}

export function AppShell({ children }: React.PropsWithChildren) {
  const pathname = usePathname();
  const navigation = [
    { label: "Research", icon: Search, href: "/research" },
    { label: "Exploration", icon: Compass, href: "/explorations" },
    { label: "Engagement", icon: WandSparkles, href: "/engagements" },
  ];
  return (
    <div className="grid min-h-screen grid-rows-[3.5rem_auto_1fr] md:grid-cols-[14rem_1fr] md:grid-rows-[3.5rem_1fr]">
      <header className="bg-background col-span-full flex items-center justify-between border-b px-4 md:px-5">
        <div className="flex items-center gap-2.5">
          <div
            aria-hidden="true"
            className="bg-primary text-primary-foreground flex size-7 items-center justify-center rounded-md"
          >
            <BriefcaseBusiness className="size-4" />
          </div>
          <span className="text-sm font-semibold tracking-tight">
            Virtual Consultancy
          </span>
        </div>
        <ThemeToggle />
      </header>

      <aside className="bg-sidebar border-b md:border-r md:border-b-0">
        <nav aria-label="Primary" className="p-2 md:p-3">
          <ul className="flex gap-1 overflow-x-auto md:flex-col">
            {navigation.map(({ label, icon: Icon, href }) => {
              const active = isNavigationItemActive(pathname, href, label);
              return (
                <li key={label}>
                  <Link
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "text-sidebar-foreground flex h-8 min-w-max items-center gap-2 rounded-md px-2.5 text-sm",
                      active
                        ? "bg-sidebar-accent text-sidebar-accent-foreground font-medium"
                        : "text-muted-foreground hover:bg-sidebar-accent/70",
                    )}
                    href={href}
                  >
                    <Icon aria-hidden="true" className="size-4" />
                    {label}
                  </Link>
                </li>
              );
            })}
          </ul>
        </nav>
        <Separator className="hidden md:block" />
      </aside>

      <main className="min-w-0 p-4 sm:p-6 lg:p-8">{children}</main>
    </div>
  );
}
