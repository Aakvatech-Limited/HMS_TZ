/**
 * The codes a row would save: what was typed or picked, else the suggested Jubilee code.
 * A suggestion of a close name only counts once the user ticks the row.
 */
export const getRowValues = (record, { draft = {}, choice } = {}) => {
  const { suggestion } = record;
  const isAccepted = suggestion && (suggestion.is_exact || choice);
  const codes = {
    nhif_code: draft.nhif_code?.trim(),
    jubilee_code:
      draft.jubilee_code ?? (isAccepted ? suggestion.jubilee_code : undefined),
  };
  return Object.fromEntries(
    Object.entries(codes).filter(
      ([key, code]) => code !== undefined && code !== (record[key] || "")
    )
  );
};

const hasValues = (record, entry) =>
  Object.keys(getRowValues(record, entry)).length > 0;

/** As the user chose, else ticked when the row has something to save. */
export const isRowTicked = (record, entry = {}) =>
  entry.choice ?? hasValues(record, entry);

export const canTick = (record, entry = {}) =>
  hasValues(record, { ...entry, choice: true });

/** "Select all" takes rows with something sure to save, never a close name by itself. */
export const canTickAll = (record, entry = {}) =>
  hasValues(record, { ...entry, choice: entry.choice === true });

/** What "select all" sets: a close name not yet accepted by hand stays not accepted. */
export const getTickAllChoice = (record, entry = {}) =>
  record.suggestion && !record.suggestion.is_exact && entry.choice !== true
    ? undefined
    : true;

/** {record name: codes} of the ticked rows that change something. */
export const getPendingRows = (records, entries) =>
  Object.fromEntries(
    records
      .filter((record) => isRowTicked(record, entries[record.name]))
      .map((record) => [
        record.name,
        getRowValues(record, entries[record.name]),
      ])
      .filter(([, values]) => Object.keys(values).length)
  );
