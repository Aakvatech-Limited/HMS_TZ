/** First letter in capitals, for example "doctors" to "Doctors". */
export const capitalize = (text = "") =>
  text.charAt(0).toUpperCase() + text.slice(1);

/** Number of records with the screen's label, for example "3 doctors", or "First 500 coverages" when more match. */
export const getCountText = (count, screen, hasMore = false) => {
  const text = `${count} ${count === 1 ? screen.label : screen.plural_label}`;
  return hasMore ? `First ${text}, filter to see the others` : text;
};

/** Dialog fields; a set_only_once field is read only when changing, an add_reqd field required when adding. */
export const getDialogFields = (fields, isEditing, isReadOnly = false) =>
  fields.map((field) => ({
    ...field,
    reqd: field.reqd || (!isEditing && field.add_reqd),
    read_only:
      isReadOnly ||
      field.read_only ||
      (isEditing && Boolean(field.set_only_once)),
  }));

/** Dialog title: "View" on a read-only screen, "Change" for a record, else "Add" with the screen label. */
export const getDialogTitle = (screen, record) => {
  if (!record) return `Add ${screen.label}`;
  const name = record[screen.title_field] || record.name;
  return `${screen.is_read_only ? "View" : "Change"} ${name}`;
};

const ACTIVE_STATUSES = ["Queued", "Running"];

/** Whether a background run of an action is still queued or running. */
export const isRunActive = (run) =>
  Boolean(run && ACTIVE_STATUSES.includes(run.status));

/** Dropdown options of one action group; a click queues that action, unless it is still running. */
export const getActionOptions = (group, runs, runAction) =>
  group.actions.map((action) => ({
    label: action.label,
    disabled: isRunActive(runs[action.key]),
    onClick: () => runAction(action),
  }));

/** Whether an action of this group is still running, so its dropdown shows the spinner. */
export const isGroupRunning = (group, runs) =>
  group.actions.some((action) => isRunActive(runs[action.key]));

/** Every action of the groups with its last run, or null when it never ran, in dropdown order. */
export const getRunRows = (groups, runs) =>
  groups.flatMap((group) =>
    group.actions.map((action) => ({
      ...action,
      run: runs[action.key] || null,
    }))
  );

/** Address of the file of a company's insurer codes. */
export const getCodesDownloadUrl = (company) =>
  `/api/method/hms_tz.api.insurer_codes.download_codes?${new URLSearchParams({
    company,
  })}`;

/** The rows an import refused, in file order, from the server's row number to message map. */
export const getImportErrorRows = (errors = {}) =>
  Object.entries(errors)
    .map(([row, message]) => ({ row: Number(row), message }))
    .sort((first, second) => first.row - second.row);
