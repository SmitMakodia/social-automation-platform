export const PLATFORMS = [
  "facebook",
  "instagram",
  "threads",
  "linkedin",
  "x",
  "youtube",
  "tiktok",
  "pinterest",
  "reddit",
] as const;

export type PlatformKey = (typeof PLATFORMS)[number];

export const PLATFORM_LABEL: Record<PlatformKey, string> = {
  facebook: "Facebook Page",
  instagram: "Instagram",
  threads: "Threads",
  linkedin: "LinkedIn",
  x: "X",
  youtube: "YouTube",
  tiktok: "TikTok",
  pinterest: "Pinterest",
  reddit: "Reddit",
};

export const PLATFORM_SLOT: Record<PlatformKey, number> = {
  facebook: 1,
  tiktok: 2,
  linkedin: 3,
  pinterest: 4,
  instagram: 5,
  threads: 6,
  x: 7,
  youtube: 8,
  reddit: 0,
};

export function seriesVar(slot: number): string {
  return slot === 0 ? "var(--series-other)" : `var(--series-${slot})`;
}

export function platformColor(platform: string): string {
  const slot = PLATFORM_SLOT[platform as PlatformKey];
  return seriesVar(slot ?? 0);
}

export function platformLabel(platform: string): string {
  return PLATFORM_LABEL[platform as PlatformKey] ?? platform;
}

export const STATUS_TONE: Record<string, "good" | "warning" | "serious" | "critical" | "neutral"> = {
  draft: "neutral",
  in_review: "warning",
  changes_requested: "serious",
  approved: "good",
  scheduled: "good",
  publishing: "warning",
  published: "good",
  partially_failed: "serious",
  failed: "critical",
  cancelled: "neutral",
  deferred: "warning",
  healthy: "good",
  degraded: "warning",
  needs_reconnect: "critical",
  revoked: "critical",
  disabled: "neutral",
  open: "warning",
  snoozed: "neutral",
  closed: "good",
  spam: "critical",
};

export const STATUS_LABEL: Record<string, string> = {
  draft: "Draft",
  in_review: "In review",
  changes_requested: "Changes requested",
  approved: "Approved",
  scheduled: "Scheduled",
  publishing: "Publishing",
  published: "Published",
  partially_failed: "Partially failed",
  failed: "Failed",
  cancelled: "Cancelled",
  deferred: "Deferred",
  healthy: "Healthy",
  degraded: "Degraded",
  needs_reconnect: "Reconnect needed",
  revoked: "Revoked",
  disabled: "Disabled",
  open: "Open",
  snoozed: "Snoozed",
  closed: "Closed",
  spam: "Spam",
  valid: "Valid",
  expiring_soon: "Expiring soon",
  expired: "Expired",
  long_lived: "Long lived",
  missing: "No token",
};

export const ERROR_CLASS_LABEL: Record<string, string> = {
  auth_expired: "Token expired",
  rate_limited: "Rate limited",
  quota_exhausted: "Quota exhausted",
  validation_failed: "Rejected by validation",
  media_processing: "Media still processing",
  transient: "Temporary upstream error",
  duplicate_content: "Duplicate content",
  permission_denied: "Permission denied",
  unknown: "Unclassified",
};
