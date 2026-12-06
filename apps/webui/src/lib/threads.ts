import { t } from "../i18n";
import type { MailItem, ThreadGroup } from "../types";

export function localPart(address: string): string {
  const at = address.indexOf("@");
  return at === -1 ? address : address.slice(0, at);
}

export function involvesMe(mail: MailItem, myAddress: string): boolean {
  return mail.from_address === myAddress || mail.to.includes(myAddress) || mail.cc.includes(myAddress);
}

function byTimestampAsc(a: MailItem, b: MailItem): number {
  const left = Date.parse(a.timestamp);
  const right = Date.parse(b.timestamp);
  const difference = (Number.isFinite(left) ? left : 0) - (Number.isFinite(right) ? right : 0);
  return difference || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
}

function allAddresses(mail: MailItem): string[] {
  return [mail.from_address, ...mail.to, ...mail.cc];
}

export function groupByThread(mails: readonly MailItem[], myAddress: string): ThreadGroup[] {
  const groups = new Map<string, MailItem[]>();
  for (const mail of mails) {
    const key = mail.thread_id || mail.id;
    const bucket = groups.get(key);
    if (bucket) {
      bucket.push(mail);
    } else {
      groups.set(key, [mail]);
    }
  }

  const threads: ThreadGroup[] = [];
  for (const [threadId, bucket] of groups) {
    const sorted = [...bucket].sort(byTimestampAsc);
    const latest = sorted[sorted.length - 1] as MailItem;
    const participants: string[] = [];
    for (const mail of sorted) {
      for (const address of allAddresses(mail)) {
        if (address === myAddress) continue;
        if (!participants.includes(address)) participants.push(address);
      }
    }
    const unreadCount = sorted.filter((mail) => mail.read === false).length;
    const root = sorted.find((mail) => mail.id === threadId);
    const topic = root ?? (sorted[0] as MailItem);
    const title = topic.subject?.trim() || topic.content.replace(/\s+/g, " ").trim().slice(0, 80) || t("noSubject");
    threads.push({
      threadId, mails: sorted, participants, latest, count: sorted.length,
      unread: unreadCount > 0, unreadCount, title, rootLoaded: root !== undefined,
    });
  }

  threads.sort((a, b) => byTimestampAsc(b.latest, a.latest));
  return threads;
}

export function threadMatchesFilter(thread: ThreadGroup, query: string): boolean {
  const needle = query.trim().toLowerCase();
  return !needle || thread.mails.some((mail) =>
    [mail.subject ?? "", mail.content, ...allAddresses(mail)].join(" ").toLowerCase().includes(needle),
  );
}

export function mergeMails(existing: readonly MailItem[], incoming: readonly MailItem[]): MailItem[] {
  const merged = new Map(existing.map((mail) => [mail.id, mail]));
  for (const mail of incoming) {
    const previous = merged.get(mail.id);
    const next = { ...previous, ...mail };
    if (mail.read === undefined && previous?.read !== undefined) next.read = previous.read;
    merged.set(mail.id, next);
  }
  return [...merged.values()];
}
