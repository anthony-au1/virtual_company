"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Plus, RefreshCw } from "lucide-react";
import Link from "next/link";

import { Button, buttonVariants } from "@/components/ui/button";
import { DeleteExplorationAction } from "@/features/exploration/components/delete-exploration-action";
import { listExplorations } from "@/features/exploration/api/explorations";
import { explorationsQueryKey } from "@/features/exploration/query-keys";
import { useWorkflowAvailability } from "@/features/workflows/availability";
import { formatDate } from "@/lib/format-date";
import { cn } from "@/lib/utils";

export function ExplorationsPage() {
  const query = useQuery({
    queryKey: explorationsQueryKey,
    queryFn: () => listExplorations(),
  });
  const availability = useWorkflowAvailability();
  const canCreate = availability.exploration === "available";

  return (
    <section aria-labelledby="page-title" className="mx-auto max-w-6xl">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-muted-foreground mb-1 text-xs font-medium tracking-wide uppercase">
            Workspace
          </p>
          <h1 id="page-title" className="text-2xl font-semibold tracking-tight">
            Explorations
          </h1>
          <p className="text-muted-foreground mt-1 max-w-2xl text-sm">
            Describe a business goal or question that investigating companies
            selected from Research could help answer.
          </p>
        </div>
        {canCreate ? (
          <Link className={cn(buttonVariants())} href="/explorations/new">
            <Plus aria-hidden="true" data-icon="inline-start" />
            New Exploration
          </Link>
        ) : (
          <p
            role={
              availability.exploration === "unknown"
                ? availability.isError
                  ? "alert"
                  : "status"
                : undefined
            }
            className="text-muted-foreground max-w-sm text-right text-sm"
          >
            {availability.exploration === "unknown"
              ? availability.isError
                ? "Creation availability could not be checked. Retry when the API is available."
                : "Checking whether a completed Research Run has qualified companies…"
              : "Complete a Research Run with at least one qualified company to create an Exploration."}
          </p>
        )}
      </div>

      {query.isPending ? (
        <div
          role="status"
          className="text-muted-foreground rounded-lg border p-8 text-center text-sm"
        >
          Loading Explorations…
        </div>
      ) : query.isError ? (
        <div
          role="alert"
          className="border-destructive/30 rounded-lg border p-6"
        >
          <h2 className="text-sm font-semibold">
            Explorations could not be loaded
          </h2>
          <p className="text-muted-foreground mt-1 text-sm">
            {query.error.message || "Check the connection and try again."}
          </p>
          <Button
            className="mt-4"
            onClick={() => void query.refetch()}
            size="sm"
            variant="outline"
          >
            <RefreshCw aria-hidden="true" data-icon="inline-start" />
            Try again
          </Button>
        </div>
      ) : query.data.items.length === 0 ? (
        <div className="rounded-lg border border-dashed p-10 text-center">
          <h2 className="text-sm font-semibold">No Explorations yet</h2>
          <p className="text-muted-foreground mt-1 text-sm">
            Create an Exploration to connect a business goal or question with
            investigation of companies you will select from Research.
          </p>
          {canCreate ? (
            <Link
              className={cn(buttonVariants({ className: "mt-4" }))}
              href="/explorations/new"
            >
              <Plus aria-hidden="true" data-icon="inline-start" />
              New Exploration
            </Link>
          ) : null}
        </div>
      ) : (
        <div className="overflow-hidden rounded-lg border">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[600px] text-left text-sm">
              <thead className="bg-muted/50 text-muted-foreground border-b text-xs">
                <tr>
                  <th className="px-4 py-3 font-medium">Exploration name</th>
                  <th className="px-4 py-3 font-medium">Maximum obligations</th>
                  <th className="px-4 py-3 font-medium">Updated</th>
                  <th className="px-4 py-3 text-right font-medium">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {[...query.data.items]
                  .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
                  .map((item) => (
                    <tr className="hover:bg-muted/20" key={item.id}>
                      <td className="max-w-2xl px-4 py-3">
                        <div>
                          <Link
                            aria-label={`Exploration ${item.name}`}
                            className="font-medium hover:underline"
                            href={`/explorations/${item.id}`}
                          >
                            {preview(item.name)}
                          </Link>
                          <p className="text-muted-foreground mt-1 text-xs">
                            {preview(item.business_context)}
                          </p>
                        </div>
                      </td>
                      <td className="px-4 py-3 tabular-nums">
                        {item.max_obligations}
                      </td>
                      <td className="text-muted-foreground px-4 py-3 whitespace-nowrap">
                        {formatDate(item.updated_at)}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <div className="flex justify-end gap-1">
                          <Link
                            aria-label={`Open Exploration ${item.name}`}
                            className={cn(
                              buttonVariants({ size: "sm", variant: "ghost" }),
                            )}
                            href={`/explorations/${item.id}`}
                          >
                            Open{" "}
                            <ArrowRight
                              aria-hidden="true"
                              data-icon="inline-end"
                            />
                          </Link>
                          <DeleteExplorationAction
                            explorationId={item.id}
                            navigateOnSuccess={false}
                          />
                        </div>
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </section>
  );
}

function preview(value: string): string {
  const normalized = value.replace(/\s+/g, " ").trim();
  return normalized.length > 120 ? `${normalized.slice(0, 117)}…` : normalized;
}
