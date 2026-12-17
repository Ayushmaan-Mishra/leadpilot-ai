"use client";

import { EmptyState } from "@/components/shared/empty-state";
import { PageHeader } from "@/components/shared/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useAsync } from "@/hooks/use-async";
import { api } from "@/lib/api";

function SettingRow({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-4 border-b border-slate-100 py-2 text-sm last:border-0">
      <span className="text-slate-500">{label}</span>
      <span className="font-medium text-slate-900">{value}</span>
    </div>
  );
}

function SimBadge({ on }: { on: boolean }) {
  return (
    <Badge variant="outline" className={on ? "border-amber-200 bg-amber-50 text-amber-800" : ""}>
      {on ? "Simulated" : "Live (if configured)"}
    </Badge>
  );
}

export default function SettingsPage() {
  const { data, loading, error, reload } = useAsync(() => api.settings(), []);

  return (
    <div>
      <PageHeader
        title="Settings"
        description="Public, read-only configuration exposed by the API. Secrets and API keys are never returned or displayed."
        actions={
          <Button variant="outline" size="sm" onClick={() => void reload()}>
            Refresh
          </Button>
        }
      />

      <div className="mb-4 rounded-md border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-600">
        API keys, webhook secrets, and provider credentials are stored server-side only. This page
        cannot reveal them.
      </div>

      {loading ? (
        <div className="grid gap-4 lg:grid-cols-2">
          <Skeleton className="h-40 w-full" />
          <Skeleton className="h-40 w-full" />
        </div>
      ) : null}
      {error ? <EmptyState title="Failed to load settings" description={error} /> : null}

      {data ? (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card className="shadow-none">
            <CardHeader>
              <CardTitle className="text-sm">Runtime</CardTitle>
            </CardHeader>
            <CardContent>
              <SettingRow label="App version" value={data.app_version} />
              <SettingRow label="Phase" value={data.phase} />
              <SettingRow label="Demo mode" value={data.demo_mode ? "Yes" : "No"} />
              <SettingRow label="LLM provider" value={data.llm_provider} />
              <SettingRow label="Gemini model" value={data.gemini_model} />
            </CardContent>
          </Card>

          <Card className="shadow-none">
            <CardHeader>
              <CardTitle className="text-sm">Qualification & scoring</CardTitle>
            </CardHeader>
            <CardContent>
              <SettingRow label="Prompt version" value={data.qualification_prompt_version} />
              <SettingRow label="Scoring version" value={data.scoring_version} />
              <SettingRow label="Hot threshold" value={data.hot_threshold} />
              <SettingRow label="Warm threshold" value={data.warm_threshold} />
              <SettingRow
                label="Automation confidence threshold"
                value={data.automation_confidence_threshold}
              />
              <SettingRow label="Max clarifying questions" value={data.max_clarifying_questions} />
              <SettingRow label="Clarification expiry (hours)" value={data.clarification_expiry_hours} />
            </CardContent>
          </Card>

          <Card className="shadow-none">
            <CardHeader>
              <CardTitle className="text-sm">Rate limits (24h)</CardTitle>
            </CardHeader>
            <CardContent>
              <SettingRow label="Max outreach" value={data.max_outreach_per_24h} />
              <SettingRow label="Max warm follow-ups" value={data.max_warm_followups_per_24h} />
              <SettingRow
                label="Max transactional replies"
                value={data.max_transactional_replies_per_24h}
              />
            </CardContent>
          </Card>

          <Card className="shadow-none">
            <CardHeader>
              <CardTitle className="text-sm">Calendar & integrations</CardTitle>
            </CardHeader>
            <CardContent>
              <SettingRow
                label="Consultation duration (min)"
                value={data.consultation_duration_minutes}
              />
              <SettingRow label="Business timezone" value={data.business_timezone} />
              <SettingRow label="Messaging" value={<SimBadge on={data.simulated_messaging} />} />
              <SettingRow label="Calendar" value={<SimBadge on={data.simulated_calendar} />} />
            </CardContent>
          </Card>
        </div>
      ) : null}
    </div>
  );
}