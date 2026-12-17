export default function Home() {
  return (
    <div className="flex flex-1 flex-col items-center justify-center bg-zinc-50 px-6 py-16 font-sans">
      <main className="w-full max-w-xl space-y-6 text-center">
        <p className="text-sm font-medium tracking-wide text-zinc-500">
          Prewise Digital · Take-home assignment
        </p>
        <h1 className="text-4xl font-semibold tracking-tight text-zinc-900">
          LeadPilot AI
        </h1>
        <p className="text-base leading-7 text-zinc-600">
          Agentic Lead Qualification &amp; Automation CRM — Phase 1 scaffolding.
          Frontend and backend health checks are live; the full workflow lands in
          later phases.
        </p>
        <div className="flex flex-col items-center gap-3 sm:flex-row sm:justify-center">
          <a
            className="inline-flex h-11 items-center justify-center rounded-md bg-zinc-900 px-5 text-sm font-medium text-white hover:bg-zinc-800"
            href="http://127.0.0.1:8000/health"
            target="_blank"
            rel="noreferrer"
          >
            Backend /health
          </a>
          <a
            className="inline-flex h-11 items-center justify-center rounded-md border border-zinc-300 bg-white px-5 text-sm font-medium text-zinc-900 hover:bg-zinc-100"
            href="http://127.0.0.1:8000/health/db"
            target="_blank"
            rel="noreferrer"
          >
            Backend /health/db
          </a>
          <a
            className="inline-flex h-11 items-center justify-center rounded-md border border-zinc-300 bg-white px-5 text-sm font-medium text-zinc-900 hover:bg-zinc-100"
            href="http://127.0.0.1:8000/docs"
            target="_blank"
            rel="noreferrer"
          >
            OpenAPI docs
          </a>
        </div>
      </main>
    </div>
  );
}
