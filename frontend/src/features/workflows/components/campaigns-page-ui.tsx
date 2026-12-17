import { Info, Plus, type LucideIcon } from "lucide-react";
import Link from "next/link";

import { Button, buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export function WorkflowCampaignHeader({
  section,
  title,
  description,
  href,
  canCreate = true,
}: {
  section: string;
  title: string;
  description: string;
  href: string;
  canCreate?: boolean;
}) {
  return (
    <header className="mb-6 flex flex-wrap items-start justify-between gap-4 border-b pb-5 sm:items-end">
      <div>
        <p className="text-muted-foreground mb-1 text-xs font-medium tracking-wide uppercase">
          {section}
        </p>
        <h1 id="page-title" className="text-2xl font-semibold tracking-tight">
          {title}
        </h1>
        <p className="text-muted-foreground mt-1 max-w-3xl text-sm">
          {description}
        </p>
      </div>
      {canCreate ? (
        <Link className={cn(buttonVariants())} href={href}>
          <Plus aria-hidden="true" data-icon="inline-start" />
          Create Campaign
        </Link>
      ) : (
        <Button disabled>
          <Plus aria-hidden="true" data-icon="inline-start" />
          Create Campaign
        </Button>
      )}
    </header>
  );
}

export function WorkflowEligibilityBanner({
  message,
  state,
  onRetry,
}: {
  message: string;
  state: "loading" | "unavailable" | "error";
  onRetry?: () => void;
}) {
  return (
    <div
      className="bg-muted/40 text-muted-foreground mb-6 flex flex-wrap items-center justify-between gap-3 rounded-lg border p-4 text-sm"
      role={state === "error" ? "alert" : "status"}
    >
      <div className="flex items-start gap-2.5">
        <Info aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
        <p>{message}</p>
      </div>
      {state === "error" && onRetry ? (
        <Button onClick={onRetry} size="sm" variant="outline">
          Try again
        </Button>
      ) : null}
    </div>
  );
}

export function WorkflowEmptyState({
  icon: Icon,
  title,
  description,
}: {
  icon: LucideIcon;
  title: string;
  description: string;
}) {
  return (
    <div className="flex min-h-64 flex-col items-center justify-center rounded-lg border p-8 text-center">
      <Icon aria-hidden="true" className="text-muted-foreground mb-4 size-8" />
      <h2 className="text-base font-semibold tracking-tight">{title}</h2>
      <p className="text-muted-foreground mt-2 max-w-md text-sm">
        {description}
      </p>
    </div>
  );
}
