export function toTitleCase(str: string) {
  return str.replace(
    /\w\S*/g,
    (text) => text.charAt(0).toUpperCase() + text.substring(1).toLowerCase()
  );
}

export function parseDecisionReason(str: string) {
  if (!str) {
    return null;
  }

  const match = str.match(
    /\*{0,2}Decision\*{0,2}:\*{0,2}\s*\*{0,2}(Include|Exclude|\w+)\*{0,2}[\s\S]*?\*{0,2}Reason\*{0,2}:\*{0,2}\s*([\s\S]+)/i
  );
  if (match) {
    const cleanReason = match[2]
      .replace(/\*\*(.+?)\*\*/g, "$1")
      .replace(/__(.+?)__/g, "$1")
      .replace(/`([^`]+)`/g, "$1")
      .trim();
    return {
      decision:
        match[1].charAt(0).toUpperCase() + match[1].slice(1).toLowerCase(),
      reason: cleanReason,
    };
  }

  return null;
}
