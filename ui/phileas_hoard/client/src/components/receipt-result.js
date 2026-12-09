export function receiptOutcome(details, receiptLines, scale) {
  const amounts = {
    matched: Number.isSafeInteger(details?.matched_minor) ? details.matched_minor / scale : null,
    remaining: Number.isSafeInteger(details?.remaining_minor) ? details.remaining_minor / scale : null,
  };
  const titles = new Map(receiptLines.map((line) => [line.line_id, line.title || line.line_id]));
  const applied = Array.isArray(details?.applied) ? details.applied.filter((line) => Number.isFinite(line?.quantity))
    .map((line) => ({ ...line, title: titles.get(line.line_id) || line.line_id })) : null;
  return { amounts, applied };
}
