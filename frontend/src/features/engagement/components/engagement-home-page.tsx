import Link from "next/link";

export function EngagementHomePage() {
  return (
    <section aria-labelledby="page-title" className="mx-auto max-w-4xl">
      <p className="text-muted-foreground mb-1 text-xs font-medium tracking-wide uppercase">Workflow</p>
      <h1 id="page-title" className="text-2xl font-semibold tracking-tight">Engagement</h1>
      <p className="text-muted-foreground mt-1 max-w-2xl text-sm">
        Turn Exploration results into proposed strategies, discovered contacts, and editable outreach drafts.
      </p>
      <div className="mt-6 rounded-lg border border-dashed p-8">
        <p className="text-sm font-medium">Engagement pages are being prepared</p>
        <p className="text-muted-foreground mt-1 text-sm">
          Campaign and execution screens will be added in subsequent phases.
        </p>
        <Link className="mt-4 inline-block text-sm font-medium underline underline-offset-4" href="/explorations">
          Browse Explorations
        </Link>
      </div>
    </section>
  );
}
