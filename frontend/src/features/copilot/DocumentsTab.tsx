import { useRef, useState, type FormEvent } from "react";

import { extractErrorMessage } from "@/api/client";
import {
  DOCUMENT_STATUS_LABELS,
  VISIBILITY_OPTIONS,
  useCopilotDocuments,
  useDeleteCopilotDocument,
  useRetryCopilotDocument,
  useUploadCopilotDocument,
  type CopilotDocument,
  type CopilotDocumentStatus,
} from "@/api/copilot";
import { useSuppliers } from "@/api/suppliers";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { ConfirmDialog } from "@/components/ui/ConfirmDialog";
import { EmptyState } from "@/components/ui/EmptyState";
import { ErrorState } from "@/components/ui/ErrorState";
import { Input } from "@/components/ui/Input";
import { Label } from "@/components/ui/Label";
import { LoadingState } from "@/components/ui/LoadingState";
import { Select } from "@/components/ui/Select";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { useToast } from "@/components/ui/toast-context";
import { formatDateTime } from "@/lib/utils";

const SUPPLIER_PAGE_SIZE = 100;
const FILE_ACCEPT = ".pdf,.txt,.md,application/pdf,text/plain";

// The badge colours come from the shared status tones; these keys map the document states onto them.
const TONE_OF_STATUS: Record<CopilotDocumentStatus, string> = {
  pending: "pending",
  indexing: "submitted",
  ready: "approved",
  failed: "exception",
};

function UploadForm() {
  const { showToast } = useToast();
  const upload = useUploadCopilotDocument();
  const { data: suppliers } = useSuppliers({ page: 1, page_size: SUPPLIER_PAGE_SIZE, is_active: true });
  const fileRef = useRef<HTMLInputElement>(null);
  const [title, setTitle] = useState("");
  const [supplierId, setSupplierId] = useState("");
  const [visibility, setVisibility] = useState("");
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const file = fileRef.current?.files?.[0];
    if (!file) {
      setError("Choose a PDF or text file to upload.");
      return;
    }
    setError(null);
    try {
      const saved = await upload.mutateAsync({
        file,
        title: title.trim() || undefined,
        supplier_id: supplierId ? Number(supplierId) : undefined,
        required_permission: visibility || undefined,
      });
      showToast(saved.already_uploaded ? "This file was already uploaded" : "Document uploaded");
      setTitle("");
      if (fileRef.current) fileRef.current.value = "";
    } catch (failure) {
      setError(extractErrorMessage(failure));
    }
  };

  return (
    <form onSubmit={(event) => void submit(event)} className="grid gap-3 sm:grid-cols-2">
      <div>
        <Label htmlFor="copilot-file">File</Label>
        <input id="copilot-file" ref={fileRef} type="file" accept={FILE_ACCEPT} className="block w-full text-sm" />
      </div>
      <div>
        <Label htmlFor="copilot-title">Title (optional)</Label>
        <Input id="copilot-title" value={title} maxLength={200} onChange={(event) => setTitle(event.target.value)} />
      </div>
      <div>
        <Label htmlFor="copilot-supplier">Supplier (optional)</Label>
        <Select id="copilot-supplier" value={supplierId} onChange={(event) => setSupplierId(event.target.value)}>
          <option value="">Not tied to a supplier</option>
          {suppliers?.items.map((supplier) => (
            <option key={supplier.id} value={supplier.id}>
              {supplier.name}
            </option>
          ))}
        </Select>
      </div>
      <div>
        <Label htmlFor="copilot-visibility">Who can read answers from it</Label>
        <Select id="copilot-visibility" value={visibility} onChange={(event) => setVisibility(event.target.value)}>
          {VISIBILITY_OPTIONS.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </Select>
      </div>
      {error && (
        <p role="alert" className="text-sm text-danger-fg sm:col-span-2">
          {error}
        </p>
      )}
      <div className="sm:col-span-2">
        <Button type="submit" loading={upload.isPending}>
          {upload.isPending ? "Uploading…" : "Upload document"}
        </Button>
      </div>
    </form>
  );
}

interface DocumentRowProps {
  document: CopilotDocument;
  canManage: boolean;
  busy: boolean;
  onRetry: (document: CopilotDocument) => void;
  onDelete: (document: CopilotDocument) => void;
}

function DocumentRow({ document, canManage, busy, onRetry, onDelete }: DocumentRowProps) {
  const detail = [
    document.supplier_name,
    document.page_count !== null ? `${document.page_count} ${document.page_count === 1 ? "page" : "pages"}` : null,
    document.status === "ready"
      ? `${document.chunk_count} ${document.chunk_count === 1 ? "passage" : "passages"}`
      : null,
    `added ${formatDateTime(document.created_at)} by ${document.uploaded_by.full_name}`,
  ].filter(Boolean);

  return (
    <li className="flex flex-col gap-2 py-3 sm:flex-row sm:items-start sm:justify-between">
      <div className="min-w-0 space-y-1">
        <p className="break-words text-sm font-medium text-text-primary">{document.title}</p>
        <p className="break-words text-sm text-text-secondary">{detail.join(" · ")}</p>
        {document.status === "failed" && document.error_message && (
          <p className="break-words text-sm text-danger-fg">{document.error_message}</p>
        )}
      </div>
      <div className="flex shrink-0 flex-wrap items-center gap-2">
        <StatusBadge status={TONE_OF_STATUS[document.status]} label={DOCUMENT_STATUS_LABELS[document.status]} />
        {canManage && document.can_retry && (
          <Button
            size="sm"
            variant="secondary"
            disabled={busy}
            aria-label={`Try again: ${document.title}`}
            onClick={() => onRetry(document)}
          >
            Try again
          </Button>
        )}
        {canManage && (
          <Button
            size="sm"
            variant="ghost"
            disabled={busy}
            aria-label={`Delete ${document.title}`}
            onClick={() => onDelete(document)}
          >
            Delete
          </Button>
        )}
      </div>
    </li>
  );
}

interface DocumentsTabProps {
  canManage: boolean;
}

/** The documents the Copilot reads: upload, see whether each one is ready, retry a failed one, remove one. */
export function DocumentsTab({ canManage }: DocumentsTabProps) {
  const { showToast } = useToast();
  const { data: documents, isLoading, isError } = useCopilotDocuments();
  const retry = useRetryCopilotDocument();
  const remove = useDeleteCopilotDocument();
  const [toDelete, setToDelete] = useState<CopilotDocument | null>(null);

  const handleRetry = async (document: CopilotDocument) => {
    try {
      await retry.mutateAsync(document.id);
      showToast("Reading the document again");
    } catch (error) {
      showToast(extractErrorMessage(error), "error");
    }
  };

  const handleDelete = async () => {
    if (!toDelete) return;
    try {
      await remove.mutateAsync(toDelete.id);
      showToast("Document deleted");
    } catch (error) {
      showToast(extractErrorMessage(error), "error");
    } finally {
      setToDelete(null);
    }
  };

  return (
    <div className="space-y-4">
      {canManage && (
        <Card padding="md" className="space-y-3">
          <div>
            <h2 className="text-base font-semibold text-text-primary">Add a document</h2>
            <p className="text-sm text-text-secondary">
              Contracts and policies as PDF or text. The Copilot reads them and cites them in its answers.
            </p>
          </div>
          <UploadForm />
        </Card>
      )}

      <Card padding="md">
        {isLoading && <LoadingState label="Loading documents…" />}
        {isError && <ErrorState message="The documents could not be loaded." />}
        {documents && documents.length === 0 && (
          <EmptyState
            title="No documents yet"
            description={canManage ? "Add a contract above to start asking questions." : "Nothing has been added yet."}
          />
        )}
        {documents && documents.length > 0 && (
          <ul className="divide-y divide-border">
            {documents.map((document) => (
              <DocumentRow
                key={document.id}
                document={document}
                canManage={canManage}
                busy={retry.isPending || remove.isPending}
                onRetry={(doc) => void handleRetry(doc)}
                onDelete={setToDelete}
              />
            ))}
          </ul>
        )}
      </Card>

      <ConfirmDialog
        isOpen={toDelete !== null}
        title="Delete document"
        message={`"${toDelete?.title ?? ""}" and what the Copilot learned from it will be removed. This cannot be undone.`}
        confirmLabel="Delete"
        variant="danger"
        isLoading={remove.isPending}
        onConfirm={() => void handleDelete()}
        onCancel={() => setToDelete(null)}
      />
    </div>
  );
}
