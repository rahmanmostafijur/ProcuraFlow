import { useCopilotStatus } from "@/api/copilot";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorState } from "@/components/ui/ErrorState";
import { LoadingState } from "@/components/ui/LoadingState";
import { PageHeader } from "@/components/ui/PageHeader";
import { Tabs, type TabItem } from "@/components/ui/Tabs";

import { AskTab } from "./AskTab";
import { DocumentsTab } from "./DocumentsTab";

/** Questions about the uploaded documents, and the documents themselves. Purchasing runs live on each request. */
export function CopilotPage() {
  const { data: status, isLoading, isError } = useCopilotStatus();

  if (isLoading) return <LoadingState label="Loading…" />;
  if (isError || !status) return <ErrorState message="The Copilot could not be reached." />;

  const canRead = status.can_ask || status.can_manage_documents;
  if (!status.enabled || !canRead) {
    return (
      <div>
        <PageHeader title="Copilot" />
        <EmptyState
          title={status.enabled ? "You do not have access to the Copilot" : "The Copilot is not switched on"}
          description={
            status.enabled
              ? "Ask an administrator to give you access."
              : "An administrator can switch it on in the server settings."
          }
        />
      </div>
    );
  }

  const tabs: TabItem[] = [
    ...(status.can_ask ? [{ id: "ask", label: "Ask", content: <AskTab /> }] : []),
    { id: "documents", label: "Documents", content: <DocumentsTab canManage={status.can_manage_documents} /> },
  ];

  return (
    <div>
      <PageHeader
        title="Copilot"
        description="Ask questions about your contracts and policies. Answers show the pages they came from."
      />
      <Tabs label="Copilot" tabs={tabs} />
    </div>
  );
}
