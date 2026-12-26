export type RepositoryStatus = "queued" | "analyzing" | "ready" | "failed";
export function statusLabel(status: string): string {
  return ({ queued: "Queued", analyzing: "Analyzing", ready: "Ready", failed: "Failed" } as Record<string, string>)[status] ?? "Unknown";
}
