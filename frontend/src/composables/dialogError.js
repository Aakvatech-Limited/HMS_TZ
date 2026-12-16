import { hasInjectionContext, inject, provide, ref } from "vue";

const DIALOG_ERROR = Symbol("dialogError");

/** Owns the error a dialog shows; errors reported by components inside it land here instead of a toast. */
export const provideDialogError = () => {
  const dialogError = ref(null);
  provide(DIALOG_ERROR, dialogError);
  return dialogError;
};

/** The error of the nearest dialog, or null outside a dialog. */
export const injectDialogError = () =>
  hasInjectionContext() ? inject(DIALOG_ERROR, null) : null;

/** The exception name of a failed call: `type` on a FrappeResponseError, `exc_type` on an older reply. */
export const errorType = (error) => error?.type || error?.exc_type;

/** The server's message of a FrappeResponseError, without the "Type: " it puts in front. */
export const serverMessage = (error) => {
  const prefix = `${error.type}: `;
  return error.message.startsWith(prefix)
    ? error.message.slice(prefix.length)
    : error.message;
};

export const isFrappeResponseError = (error) =>
  error?.name === "FrappeResponseError";

/** The title and message an insurance provider sent with a ProviderReplyError, else null. */
export const providerReplyOf = (error) => {
  if (errorType(error) !== "ProviderReplyError") return null;
  return JSON.parse(
    isFrappeResponseError(error) ? serverMessage(error) : error.messages[0]
  );
};
