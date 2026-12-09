// When a saved scan is old enough to say so: "no changes" from an old listing may only mean "not scanned".
export const STALE_SCAN_DAYS = 2;

export function daysSince(stamp: string, now = Date.now()): number {
  return Math.floor((now - new Date(stamp).getTime()) / 86_400_000);
}

export function isStaleScan(stamp: string, now = Date.now()): boolean {
  return daysSince(stamp, now) > STALE_SCAN_DAYS;
}
