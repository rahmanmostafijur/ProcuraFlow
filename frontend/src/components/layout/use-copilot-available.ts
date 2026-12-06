import { useCopilotStatus } from "@/api/copilot";

/**
 * True while the Procurement Copilot is switched on and the signed-in person may use it (ask questions or manage
 * documents). One rule for the Copilot nav item, the palette action and the sidebar card, so they never disagree.
 */
export function useCopilotAvailable(): boolean {
  const { data } = useCopilotStatus();
  return Boolean(data?.enabled && (data.can_ask || data.can_manage_documents));
}
