import { useState } from "react";
import type { Api, Item } from "../../api/client";
import type { Navigate } from "../../app/navigation";
import { Button } from "../../components/controls";
import { Card, Feedback, Status } from "../../components/ui";
import { useAction } from "../../hooks/useAction";
import { obj, time, txt } from "../../lib/format";

const labels: Record<string, string> = {
  database: "Database",
  workspace: "Workspace files",
  projection: "Memory projection",
  browser: "Browser",
  browserControl: "Manual browser control",
  runtime: "Runtime",
  model: "Model",
  google: "Google",
  slack: "Slack",
  mastodon: "Mastodon",
  shopify: "Shopify",
  homeassistant: "Home Assistant",
  mcp: "MCP catalogue",
};

export function ReadinessReport({ report, navigate }: { report: Item; navigate: Navigate }) {
  const usage = obj(report.usage);
  const content = JSON.stringify(report, null, 2);
  const download = () => {
    const url = URL.createObjectURL(new Blob([content], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "workspace-readiness.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  return <section aria-label="Readiness report">
    <p>Checked {time(report.checkedAt)}</p>
    {Object.entries(obj(report.checks)).map(([name, result]) => {
      const detail = obj(result);
      return <div key={name} className="record">
        <div className="record-body">
          <strong>{labels[name] ?? name}</strong>
          <p>{txt(detail.detail)}</p>
          {Boolean(detail.recovery) && <p>{txt(detail.recovery)}</p>}
        </div>
        <Status value={detail.status} />
      </div>;
    })}
    {Boolean(usage.runId) && <p className="break-text">
      Model run {txt(usage.runId)} · {txt(usage.inputTokens)} input tokens · {txt(usage.outputTokens)} output tokens
      {usage.status === "failed" && " · Includes the failed-run budget charge"}
    </p>}
    {report.recorded === false && <p>The workspace could not save this check to Activity.</p>}
    {Boolean(report.eventId) && <div className="button-row">
      <Button label="Open diagnostic in Activity" onClick={() => navigate("Activity", txt(report.eventId))} />
    </div>}
    <details>
      <summary>Review diagnostic export</summary>
      <pre className="break-text">{content}</pre>
      <Button label="Download readiness report" onClick={download} />
    </details>
  </section>;
}

export function Readiness({ api, navigate }: { api: Api; navigate: Navigate }) {
  const [report, setReport] = useState<Item | null>(null);
  const [provider, setProvider] = useState("slack");
  const [confirmModel, setConfirmModel] = useState(false);
  const action = useAction();
  const check = (name: string, allowModelUsage = false) => void action.run(async () => {
    setConfirmModel(false);
    setReport(await api("/readiness", { check: name, ...(allowModelUsage ? { allowModelUsage: true } : {}) }));
  });
  return <Card title="Setup diagnostics">
    <p>Check local storage and browser setup, or verify a selected connector with its saved grant.</p>
    <div className="button-row">
      <Button label="Check local runtime" onClick={() => check("local")} isDisabled={action.busy} />
      <Button label="Check Google read access" onClick={() => check("google")} isDisabled={action.busy} />
      <Button label="Check model (uses model tokens)" onClick={() => setConfirmModel(true)} isDisabled={action.busy} />
    </div>
    <div className="inline-form">
      <label className="native-field">Provider for readiness check
        <select value={provider} onChange={(event) => setProvider(event.target.value)} disabled={action.busy}>
          {["slack", "mastodon", "shopify", "homeassistant"].map(name => <option value={name} key={name}>{labels[name]}</option>)}
        </select>
      </label>
      <Button label="Check provider read access" onClick={() => check(provider)} isDisabled={action.busy} />
    </div>
    {confirmModel && <section aria-label="Confirm model usage">
      <p>This sends a short request to the configured model. It may incur a charge and uses the workspace token budget.</p>
      <div className="button-row">
        <Button label="Run paid model check" onClick={() => check("model", true)} isDisabled={action.busy} />
        <Button label="Cancel model check" onClick={() => setConfirmModel(false)} />
      </div>
    </section>}
    <Feedback loading={action.busy} error={action.error} />
    {report && <ReadinessReport report={report} navigate={navigate} />}
  </Card>;
}
