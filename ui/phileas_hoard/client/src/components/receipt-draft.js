export function fillMissingQuantities(lines, draft) {
  const updated = { ...draft };
  for (const line of lines) {
    if (line.pending > 0 && (updated[line.line_id] === "" || updated[line.line_id] == null)) {
      updated[line.line_id] = String(line.pending);
    }
  }
  return updated;
}

export function localDay(now = new Date()) {
  return [now.getFullYear(), now.getMonth() + 1, now.getDate()].map((part) => String(part).padStart(2, "0")).join("-");
}
