import { useEffect, useRef, useState } from "react";
import { Button } from "../../components/controls";
import { type Api } from "../../api/client";
import { txt, list, time } from "../../lib/format";
import { session, setSession } from "../../lib/session";
import { useResource } from "../../hooks/useResource";
import { useAction } from "../../hooks/useAction";
import { Empty, Card, Feedback } from "../../components/ui";
import { type Navigate } from "../../app/navigation";

export function Inbox({
  api,
  navigate,
  receiptId,
}: {
  api: Api;
  navigate: Navigate;
  receiptId?: string;
}) {
  const resource = useResource(api, receiptId ? `/notifications/${encodeURIComponent(receiptId)}` : "/notifications", true);
  const action = useAction(resource.reload);
  const [enabled, setEnabled] = useState(
    () =>
      session("harness-notifications") === "yes" &&
      typeof Notification !== "undefined" &&
      Notification.permission === "granted",
  );
  const seen = useRef<Set<string> | null>(null);
  const notifications = list(resource.data, "notifications");
  const items = receiptId ? resource.data.id === receiptId ? [resource.data] : [] : notifications;
  useEffect(() => {
    if (resource.loading || receiptId) return;
    if (
      enabled &&
      typeof Notification !== "undefined" &&
      Notification.permission === "granted" &&
      seen.current
    )
      for (const item of notifications)
        if (!seen.current.has(txt(item.id)) && !item.readAt && !item.read)
          new Notification(txt(item.title) || "Personal Harness", {
            body: txt(item.body ?? item.message).slice(0, 240),
          });
    seen.current = new Set(notifications.map((item) => txt(item.id)));
  }, [resource.data, resource.loading, enabled, receiptId]);
  const enable = () =>
    void action.run(async () => {
      if (typeof Notification === "undefined")
        throw new Error(
          "Desktop notifications are not supported in this browser.",
        );
      const permission = await Notification.requestPermission();
      if (permission !== "granted")
        throw new Error(
          "Permission was not granted. Results remain available in Inbox.",
        );
      setSession("harness-notifications", "yes");
      setEnabled(true);
    });
  return (
    <>
      {receiptId && <Button label="All inbox receipts" onClick={() => navigate("Inbox")} />}
      <Feedback
        loading={resource.loading}
        error={resource.error || action.error}
      />
      <Card
        title="Your attention, when it matters"
        actions={
          <Button
            label={
              enabled ? "Desktop notices enabled" : "Enable desktop notices"
            }
            variant="secondary"
            isDisabled={enabled || action.busy}
            onClick={enable}
          />
        }
      >
        <p className="section-description">
          Results persist in this inbox. Desktop notices run while Inbox is
          open; they are not push delivery after closing the app.
        </p>
      </Card>
      <section className="record-list">
        {!items.length && !resource.loading && !receiptId && (
          <Empty title="You're all caught up.">
            Meaningful results and requests will appear here.
          </Empty>
        )}
        {items.map((item) => (
          <article
            className={`record ${item.readAt || item.read ? "" : "unread-record"}`}
            key={txt(item.id)}
          >
            <div className="record-body">
              <div className="task-heading">
                <h3>{txt(item.title) || "Update"}</h3>
                <span className="record-meta">
                  {time(item.createdAt ?? item.created_at)}
                </span>
              </div>
              <p>{txt(item.body ?? item.message)}</p>
              <div className="button-row">
                {!receiptId && <Button label="Inspect receipt" variant="ghost" onClick={() => navigate("Inbox", txt(item.id))} />}
                {Boolean(item.approvalId) &&
                  <Button label="View approval" variant="ghost" onClick={() => navigate("Approvals", txt(item.approvalId))} />}
                {item.workflowId
                  ? <Button label="View workflow" variant="ghost" onClick={() => navigate("Workflows", txt(item.workflowId))} />
                  : Boolean(item.taskId) &&
                    <Button label="View task" variant="ghost" onClick={() => navigate("Tasks", txt(item.taskId))} />}
                {Boolean(item.dreamDocumentId) && (
                  <Button
                    label="Open nightly dream"
                    variant="ghost"
                    onClick={() => navigate("History", txt(item.dreamDocumentId), "document")}
                  />
                )}
              </div>
            </div>
            {!item.readAt && !item.read && (
              <Button
                label="Mark read"
                variant="secondary"
                isDisabled={action.busy}
                onClick={() =>
                  void action.run(() =>
                    api(
                      `/notifications/${encodeURIComponent(txt(item.id))}/read`,
                      {},
                    ),
                  )
                }
              />
            )}
          </article>
        ))}
      </section>
    </>
  );
}
