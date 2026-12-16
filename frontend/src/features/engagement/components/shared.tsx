import Link from "next/link";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { formatDate } from "@/lib/format-date";

export const PAGE_SIZE = 25;

export function PageHeader({
  eyebrow = "Engagement",
  title,
  description,
  actions,
}: {
  eyebrow?: string;
  title: string;
  description?: string;
  actions?: React.ReactNode;
}) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-4 border-b pb-5">
      <div>
        <p className="text-muted-foreground mb-1 text-xs font-medium tracking-wide uppercase">
          {eyebrow}
        </p>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {description ? (
          <p className="text-muted-foreground mt-1 max-w-3xl text-sm">
            {description}
          </p>
        ) : null}
      </div>
      {actions}
    </header>
  );
}

export function PageNavigation({
  total,
  offset,
  limit,
  onChange,
}: {
  total: number;
  offset: number;
  limit: number;
  onChange: (offset: number) => void;
}) {
  const first = total === 0 ? 0 : offset + 1;
  const last = Math.min(offset + limit, total);
  return (
    <nav
      aria-label="Pagination"
      className="flex flex-wrap items-center justify-between gap-3 border-t px-3 py-3"
    >
      <p className="text-muted-foreground text-xs" aria-live="polite">
        Showing {first}–{last} of {total}
      </p>
      <div className="flex gap-2">
        <Button
          disabled={offset === 0}
          onClick={() => onChange(Math.max(0, offset - limit))}
          size="sm"
          variant="outline"
        >
          Previous
        </Button>
        <Button
          disabled={offset + limit >= total}
          onClick={() => onChange(offset + limit)}
          size="sm"
          variant="outline"
        >
          Next
        </Button>
      </div>
    </nav>
  );
}

export function RunStatus({ status }: { status: string }) {
  const tone =
    status === "COMPLETED"
      ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
      : status === "FAILED" || status === "CANCELLED"
        ? "bg-destructive/10 text-destructive"
        : "bg-amber-500/10 text-amber-700 dark:text-amber-300";
  return (
    <Badge className={tone} variant="secondary">
      {status.replaceAll("_", " ")}
    </Badge>
  );
}

export function StrategyStatus({ status }: { status: string }) {
  const tone =
    status === "APPROVED"
      ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
      : status === "DISCARDED"
        ? "bg-muted text-muted-foreground"
        : "bg-amber-500/10 text-amber-700 dark:text-amber-300";
  return (
    <Badge className={tone} variant="secondary">
      {status}
    </Badge>
  );
}

export function Unavailable({ value }: { value: string | null }) {
  return <time>{formatDate(value)}</time>;
}

export function RetryPanel({
  title,
  message,
  onRetry,
}: {
  title: string;
  message: string;
  onRetry: () => void;
}) {
  return (
    <div className="border-destructive/30 rounded-lg border p-5" role="alert">
      <h2 className="text-sm font-semibold">{title}</h2>
      <p className="text-muted-foreground mt-1 text-sm">{message}</p>
      <Button className="mt-3" onClick={onRetry} size="sm" variant="outline">
        Try again
      </Button>
    </div>
  );
}

export function BackLink({
  href,
  children,
}: React.PropsWithChildren<{ href: string }>) {
  return (
    <Link
      className="text-muted-foreground hover:text-foreground mb-4 inline-flex text-sm hover:underline"
      href={href}
    >
      ← {children}
    </Link>
  );
}
