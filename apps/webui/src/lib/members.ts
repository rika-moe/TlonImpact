export function selfMemberId(username: string): string {
  return `human:${username}`;
}

export function memberAddress(memberId: string): string {
  const local = memberId.startsWith("human:") ? memberId.slice("human:".length) : memberId;
  return `${local}@tlon.internal`;
}
