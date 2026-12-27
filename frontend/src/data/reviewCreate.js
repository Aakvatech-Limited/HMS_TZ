/** Rows whose name or NHIF code holds every word of the search text. */
export const filterRows = (rows, search = "") => {
  const words = search.toLowerCase().split(/\s+/).filter(Boolean);
  return rows.filter((row) => {
    const text = `${row.name} ${row.nhif_code || ""}`.toLowerCase();
    return words.every((word) => text.includes(word));
  });
};

/** Whether the row can still be created. */
export const isSelectable = (row) => !row.exists && !row.missing?.length;

/** Keys "select all" ticks: every row that can be created. */
export const getSelectableKeys = (rows) =>
  rows.filter(isSelectable).map((row) => row.key);

/** Those of the keys whose row is listed and can still be created. */
export const keepSelectable = (rows, keys) => {
  const selectable = new Set(getSelectableKeys(rows));
  return [...keys].filter((key) => selectable.has(key));
};

/** Rows drawn at a time; "select all" still ticks the rows not drawn yet. */
export const PAGE_SIZE = 100;

/**
 * The rows to draw: the pinned ones first, so no row with a problem is left out of sight.
 * Pins outlive the error message, so a row does not move while it is being corrected.
 */
export const getShownRows = (rows, pinned, limit) =>
  [...rows]
    .sort((a, b) => pinned.has(b.key) - pinned.has(a.key))
    .slice(0, limit);

/** A fetcher whose answer is dropped when the screen no longer asks for those params. */
export const ignoreStale = (fetcher, isCurrent) => async (options) => {
  const drop = () => {
    // the resource ignores an AbortError
    if (!isCurrent(options.params))
      throw new DOMException("Superseded", "AbortError");
  };
  try {
    const data = await fetcher(options);
    drop();
    return data;
  } catch (error) {
    drop();
    throw error;
  }
};

/** The summary line and failed rows of a run; its result is JSON, plain text or empty. */
export const getRunOutcome = (run) => {
  let result = run?.result || "";
  if (result.startsWith("{")) result = JSON.parse(result);
  const summary = typeof result === "string" ? result : result.message;
  return {
    summary: summary || run?.error || "",
    rowErrors: result.row_errors || {},
  };
};

/** Why the list is empty. The counts cover all rows, not only the listed ones. */
export const getEmptyMessage = (review, created, search = "") => {
  const { total_count: total, existing_count: existing } = review;
  if (created === "No" && total && existing === total)
    return "Everything here is already created. Choose Yes to see it.";
  if (search.trim()) return "No rows match your search.";
  if (created === "Yes" && total && !existing)
    return "Nothing is created yet.";
  return "Nothing to show.";
};

/** Columns of a row the user may change before it is created, as far as the service has them. */
export const EDIT_COLUMNS = [
  { key: "item_group", label: "Item group" },
  { key: "modality_type", label: "Modality type" },
  { key: "service_unit", label: "Service unit" },
];

export const getColumns = (options = {}) =>
  EDIT_COLUMNS.filter((column) => options[column.key]);

/** Columns one choice can fill on every ticked row. */
export const getBulkColumns = (columns) =>
  columns.filter((column) =>
    ["item_group", "service_unit"].includes(column.key)
  );

/** The edits with the value set on each of the rows. */
export const setForRows = (edits, keys, column, value) => ({
  ...edits,
  ...Object.fromEntries(
    keys.map((key) => [key, { ...edits[key], [column]: value }])
  ),
});

/** A row's value: what the user typed, else what the list gave. */
export const getRowValue = (row, edits, column) =>
  (row.exists ? undefined : edits[row.key]?.[column]) ?? row[column] ?? "";

/** The edits of the chosen rows, to send with a creation. */
export const getChosenEdits = (edits, keys) =>
  Object.fromEntries(
    keys.filter((key) => edits[key]).map((key) => [key, edits[key]])
  );
