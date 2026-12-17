"use client";

import { BriefcaseBusiness, Compass, Search, WandSparkles } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import { ThemeToggle } from "@/components/layout/theme-toggle";
import { useWorkflowAvailability } from "@/features/workflows/availability";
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
  const availability = useWorkflowAvailability();
  const navigation = [
    {
      label: "Research",
      icon: Search,
      href: "/research",
      availability: "available" as const,
    },
    {
      label: "Explorations",
      icon: Compass,
      href: "/explorations",
      availability: availability.exploration,
    },
    {
      label: "Engagement",
      icon: WandSparkles,
      href: "/engagements",
      availability: availability.engagement,
    },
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
            {navigation.map(
              ({ label, icon: Icon, href, availability: state }) => {
                const active = href
                  ? isNavigationItemActive(pathname, href, label)
                  : false;
                const disabledReason =
                  state === "unknown"
                    ? availability.isError
                      ? "Workflow eligibility could not be checked. Try again when the API is available."
                      : availability.isLoading
                        ? `Checking ${label} eligibility…`
                        : `Eligibility for ${label} cannot be confirmed yet.`
                    : label === "Explorations"
                      ? "Complete a Research Run with eligible results to unlock Exploration."
                      : label === "Engagement"
                        ? "Complete an Exploration Run with eligible companies and hypotheses to unlock Engagement."
                        : undefined;
                const keepHistoricalNavigationAccessible =
                  label === "Engagement" || label === "Explorations";
                return (
                  <li key={label}>
                    {href &&
                    (state === "available" ||
                      keepHistoricalNavigationAccessible) ? (
                      <Link
                        aria-current={active ? "page" : undefined}
                        title={
                          keepHistoricalNavigationAccessible &&
                          state !== "available"
                            ? label === "Engagement"
                              ? state === "unknown"
                                ? "Campaign history is available; eligibility for new Campaigns is being checked."
                                : "Campaign history is available; no eligible Exploration source is currently available."
                              : state === "unknown"
                                ? "Exploration history is available; creation eligibility is being checked."
                                : "Exploration history is available; creation eligibility is unavailable."
                            : undefined
                        }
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
                    ) : (
                      <span
                        aria-disabled="true"
                        aria-current={active ? "page" : undefined}
                        title={disabledReason}
                        className={cn(
                          "text-sidebar-foreground flex h-8 min-w-max cursor-default items-center gap-2 rounded-md px-2.5 text-sm",
                          active
                            ? "bg-sidebar-accent text-sidebar-accent-foreground font-medium"
                            : "text-muted-foreground",
                        )}
                      >
                        <Icon aria-hidden="true" className="size-4" />
                        {label}
                        {state === "unknown" && (
                          <span className="sr-only">
                            Unavailable: {disabledReason}
                          </span>
                        )}
                      </span>
                    )}
                  </li>
                );
              },
            )}
          </ul>
        </nav>
        {availability.isError && (
          <div className="px-3 pb-3">
            <p role="alert" className="text-muted-foreground text-xs">
              Workflow eligibility could not be checked.
            </p>
            <Button
              className="mt-2 h-7 px-2 text-xs"
              onClick={() => void availability.refetch()}
              size="sm"
              variant="outline"
            >
              Try availability check again
            </Button>
          </div>
        )}
        <Separator className="hidden md:block" />
        <p className="text-muted-foreground hidden px-5 py-4 text-xs leading-relaxed md:block">
          Research campaigns and qualification runs.
        </p>
      </aside>

      <main className="min-w-0 p-4 sm:p-6 lg:p-8">{children}</main>
    </div>
  );
}
