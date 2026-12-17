import { Suspense } from "react";

import { LeadDetailClient } from "./lead-detail-client";

export default function LeadDetailPage() {
  return (
    <Suspense
      fallback={
        <div className="rounded-lg border border-slate-200 bg-white p-8 text-sm text-slate-500">
          Loading lead…
        </div>
      }
    >
      <LeadDetailClient />
    </Suspense>
  );
}
