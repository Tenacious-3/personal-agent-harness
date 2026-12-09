import { type Api } from "../../api/client";
import { txt, pretty, list, time, obj } from "../../lib/format";
import { useResource } from "../../hooks/useResource";
import { Empty, Card, Feedback, Refresh } from "../../components/ui";
import { Button } from "../../components/controls";
import type { Navigate } from "../../app/navigation";

export function Activity({ api, navigate, eventId }: { api: Api; navigate: Navigate; eventId?: string }) {
  const resource = useResource(api, eventId ? `/events/${encodeURIComponent(eventId)}` : "/events", true);
  const items = eventId ? resource.data.id === eventId ? [resource.data] : [] : list(resource.data, "events");
  return (
    <>
      {eventId && <Button label="All activity" onClick={() => navigate("Activity")} />}
      <Feedback loading={resource.loading} error={resource.error} />
      <Card title="Activity log" actions={<Refresh reload={resource.reload} />}>
        <p className="section-description">
          Recorded execution and decisions. A request or approval is not proof
          that an action completed.
        </p>
      </Card>
      <section className="record-list">
        {!items.length && !resource.loading && !eventId && (
          <Empty title="Nothing recorded yet.">
            Execution and approval events appear here.
          </Empty>
        )}
        {items.map((item, index) => (
          <article className="record" key={txt(item.id) || index}>
            <div className="record-body">
              <div className="task-heading">
                <h3>{txt(item.type ?? item.kind)}</h3>
                <span className="record-meta">
                  {time(item.createdAt ?? item.created_at)}
                </span>
              </div>
              <div className="button-row">
                {!eventId && <Button label="Inspect event" onClick={() => navigate("Activity", txt(item.id))} />}
                {Boolean(item.taskId) && (
                  txt(item.type).startsWith("workflow.")
                    ? <Button label="View workflow" onClick={() => navigate("Workflows", txt(item.taskId))} />
                    : <Button label="View task" onClick={() => navigate("Tasks", txt(item.taskId))} />
                )}
                {Boolean(obj(item.detail).approvalId) &&
                  <Button label="View approval" onClick={() => navigate("Approvals", txt(obj(item.detail).approvalId))} />}
                {Boolean(obj(item.detail).agentTaskId ?? obj(item.detail).outputTaskId) &&
                  <Button label="View specialist task" onClick={() => navigate("Tasks", txt(obj(item.detail).agentTaskId ?? obj(item.detail).outputTaskId))} />}
              </div>
              {txt(item.type ?? item.kind) === "run.usage" && (
                <p className="section-description">
                  {txt(obj(item.detail ?? item.data ?? item.payload).inputTokens)} input tokens ·{" "}
                  {txt(obj(item.detail ?? item.data ?? item.payload).cachedInputTokens)} cached input tokens ·{" "}
                  {txt(obj(item.detail ?? item.data ?? item.payload).outputTokens)} output tokens ·{" "}
                  {txt(obj(item.detail ?? item.data ?? item.payload).contextCharacters)} context characters
                </p>
              )}
              <details open={eventId ? true : undefined}>
                <summary>Event details</summary>
                <pre>{pretty(item.detail ?? item.data ?? item.payload)}</pre>
              </details>
            </div>
          </article>
        ))}
      </section>
    </>
  );
}
