import { useState } from "react";
import { type Api, type Item } from "../../api/client";
import { Button, TextInput } from "../../components/controls";
import { Card, Feedback } from "../../components/ui";
import { useAction } from "../../hooks/useAction";
import { useResource } from "../../hooks/useResource";
import { txt } from "../../lib/format";

function formatLocalRun(value: number, zone: string) {
  const date = new Date(value);
  try {
    return new Intl.DateTimeFormat(undefined, { timeZone: zone, dateStyle: "medium", timeStyle: "short" }).format(date);
  } catch {
    return date.toISOString();
  }
}

export function NightlyDreamSettings({ api }: { api: Api }) {
  const settings = useResource(api, "/settings", true);
  const action = useAction(settings.reload);
  const [manual, setManual] = useState("");
  const browserTimezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const timezone = txt(settings.data.timezone);
  const ready = Boolean(timezone) && !settings.loading && !action.busy;
  const next = settings.data.nextNightlyDreamAt;
  const enabled = settings.data.nightlyDreamEnabled === true;
  const source = settings.data.timezoneSource;
  const sourceLabel = source === "manual" ? "Manual override" : source === "browser" ? "Browser setting" : "Workspace default";

  const save = (values: Item) => void action.run(() => api("/settings", values, "PATCH"));
  return <Card title="Nightly dreams">
    <Feedback loading={settings.loading} error={settings.error || action.error} />
    {timezone && <>
      <p>Timezone: {timezone} ({sourceLabel}).</p>
      <p>{enabled && typeof next === "number" ? `Next dream: ${formatLocalRun(next, timezone)}`
        : enabled ? "No run scheduled yet." : "Nightly dreams are off."}</p>
      <p>The local assistant reflects at 3:00 a.m. while it is running. After downtime, it catches up on the latest missed run.</p>
      <div className="button-row">
        <Button label={enabled ? "Disable nightly dreams" : "Enable nightly dreams"}
          isDisabled={!ready} onClick={() => save({ nightlyDreamEnabled: !enabled })} />
        <Button label="Use browser timezone" isDisabled={!ready || !browserTimezone}
          onClick={() => save({ timezone: browserTimezone, timezoneSource: "browser" })} />
      </div>
      <p>Your browser reports its device timezone without using location services.</p>
      <form className="inline-form" onSubmit={event => {
        event.preventDefault();
        if (ready && manual.trim()) save({ timezone: manual.trim(), timezoneSource: "manual" });
      }}>
        <TextInput label="Nightly dream IANA timezone" value={manual} onChange={setManual} placeholder="America/Toronto" />
        <Button label="Save nightly dream timezone" isDisabled={!ready || !manual.trim()}
          onClick={() => save({ timezone: manual.trim(), timezoneSource: "manual" })} />
      </form>
    </>}
  </Card>;
}
