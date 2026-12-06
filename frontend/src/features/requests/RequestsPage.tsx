import { Plus } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { extractErrorMessage } from "@/api/client";
import { useCreateRequest, useRequests, type PurchaseRequestInput } from "@/api/purchaseRequests";
import type { PurchaseRequest, PurchaseRequestStatus } from "@/api/types";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Checkbox } from "@/components/ui/Checkbox";
import { DataTable, type Column } from "@/components/ui/DataTable";
import { Label } from "@/components/ui/Label";
import { PageHeader } from "@/components/ui/PageHeader";
import { Pagination } from "@/components/ui/Pagination";
import { Select } from "@/components/ui/Select";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { statusLabel } from "@/components/ui/status-tones";
import { useToast } from "@/components/ui/toast-context";
import { useAuth } from "@/lib/auth-context";
import { formatCurrency, formatDate } from "@/lib/utils";

import { RequestFormModal } from "./RequestFormModal";

const PAGE_SIZE = 20;
const STATUSES: PurchaseRequestStatus[] = ["draft", "submitted", "approved", "rejected", "converted", "cancelled"];

export function RequestsPage() {
  const navigate = useNavigate();
  const { hasPermission } = useAuth();
  const { showToast } = useToast();
  const canSeeAll = hasPermission("request:read_all");
  const canCreate = hasPermission("request:create");
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState<PurchaseRequestStatus | "">("");
  const [mineOnly, setMineOnly] = useState(false);
  const [isFormOpen, setFormOpen] = useState(false);

  const { data, isLoading, isError, refetch } = useRequests({
    page,
    page_size: PAGE_SIZE,
    status: status || undefined,
    mine: canSeeAll && mineOnly ? true : undefined,
  });
  const createRequest = useCreateRequest();

  const handleCreate = async (input: PurchaseRequestInput) => {
    try {
      const created = await createRequest.mutateAsync(input);
      showToast("Request saved as a draft");
      setFormOpen(false);
      void navigate(`/requests/${created.id}`);
    } catch (error) {
      showToast(extractErrorMessage(error), "error");
    }
  };

  const isFiltered = status !== "" || mineOnly;
  const clearFilters = () => {
    setStatus("");
    setMineOnly(false);
    setPage(1);
  };

  // Sorting orders the rows on the page; the list itself is paged by the server.
  const columns: Column<PurchaseRequest>[] = [
    {
      header: "Number",
      sortValue: (row) => row.request_number,
      accessor: (row) => (
        <Link to={`/requests/${row.id}`} className="doc-number font-medium text-brand hover:underline">
          {row.request_number}
        </Link>
      ),
    },
    { header: "Title", sortValue: (row) => row.title, accessor: (row) => row.title },
    { header: "Requester", sortValue: (row) => row.requester.full_name, accessor: (row) => row.requester.full_name },
    { header: "Status", sortValue: (row) => row.status, accessor: (row) => <StatusBadge status={row.status} /> },
    {
      header: "Estimated total",
      sortValue: (row) => Number(row.estimated_total),
      accessor: (row) => formatCurrency(row.estimated_total, row.currency_code),
      isAmount: true,
    },
    { header: "Needed by", sortValue: (row) => row.needed_by, accessor: (row) => formatDate(row.needed_by) },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Requests"
        description="Ask for something to be bought; approved requests become orders."
        primaryAction={
          canCreate && (
            <Button onClick={() => setFormOpen(true)}>
              <Plus className="h-4 w-4" /> New request
            </Button>
          )
        }
      />

      <Card>
        <div className="flex flex-wrap items-end gap-4 border-b border-border p-4">
          <div className="w-full sm:w-48">
            <Label htmlFor="request_status_filter">Status</Label>
            <Select
              id="request_status_filter"
              value={status}
              onChange={(event) => {
                setStatus(event.target.value as PurchaseRequestStatus | "");
                setPage(1);
              }}
            >
              <option value="">All statuses</option>
              {STATUSES.map((value) => (
                <option key={value} value={value}>
                  {statusLabel(value)}
                </option>
              ))}
            </Select>
          </div>
          {canSeeAll && (
            <div className="pb-2">
              <Checkbox
                label="Mine"
                checked={mineOnly}
                onChange={(event) => {
                  setMineOnly(event.target.checked);
                  setPage(1);
                }}
              />
            </div>
          )}
        </div>
        <DataTable
          caption="Purchase requests"
          columns={columns}
          rows={data?.items ?? []}
          keyExtractor={(row) => row.id}
          isLoading={isLoading}
          error={isError ? "Requests could not be loaded." : null}
          onRetry={() => void refetch()}
          stickyHeader
          density="compact"
          emptyTitle={isFiltered ? "No requests match these filters" : "No requests yet"}
          emptyDescription={
            isFiltered
              ? "Try a different status, or clear the filters."
              : canCreate
                ? "Raise a new request to get started."
                : undefined
          }
          emptyAction={
            isFiltered ? (
              <Button variant="secondary" size="sm" onClick={clearFilters}>
                Clear filters
              </Button>
            ) : undefined
          }
        />
        {data && (
          <Pagination
            page={data.page}
            totalPages={data.total_pages}
            total={data.total}
            pageSize={data.page_size}
            onPageChange={setPage}
          />
        )}
      </Card>

      <RequestFormModal
        isOpen={isFormOpen}
        isSubmitting={createRequest.isPending}
        onClose={() => setFormOpen(false)}
        onSubmit={handleCreate}
      />
    </div>
  );
}
