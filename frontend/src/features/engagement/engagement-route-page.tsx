import Link from "next/link";

export function EngagementRoutePage({
  title,
  resourceId,
  parentHref = "/engagements",
}: {
  title: string;
  resourceId?: string;
  parentHref?: string;
}) {
  return (
    <section aria-labelledby="page-title" className="mx-auto max-w-4xl">
      <nav aria-label="Breadcrumb" className="text-muted-foreground mb-4 text-sm">
        <Link className="hover:underline" href="/engagements">Engagement</Link>
        {parentHref !== "/engagements" && (
          <>
            <span aria-hidden="true"> / </span>
            <Link className="hover:underline" href={parentHref}>Parent</Link>
          </>
        )}
        <span aria-hidden="true"> / </span>
        <span>{title}</span>
      </nav>
      <h1 id="page-title" className="text-2xl font-semibold tracking-tight">{title}</h1>
      {resourceId && <p className="text-muted-foreground mt-1 font-mono text-xs">{resourceId}</p>}
      <div className="mt-5 rounded-lg border border-dashed p-8">
        <p className="text-sm font-medium">Engagement frontend foundation</p>
        <p className="text-muted-foreground mt-1 text-sm">
          This route is ready for the next implementation phase. Campaign and workflow management screens are not part of Phase 8A.
        </p>
      </div>
    </section>
  );
}
