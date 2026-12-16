import { useCall } from "frappe-ui";
import { effectScope } from "vue";

/** The REST path of a whitelisted method. */
export const methodUrl = (method) => `/api/v2/method/${method}`;

/** A `useCall` for a whitelisted method that sends only on `submit()` or `reload()`. A new request aborts the one in flight. */
export const useMethod = (method, options = {}) =>
  useCall({
    url: methodUrl(method),
    method: "POST",
    immediate: false,
    ...options,
  });

/** One request through its own `useCall`, so calls made at the same time never abort each other. */
export const callMethod = (method, params, httpMethod = "POST") => {
  const scope = effectScope(true);
  const request = scope.run(() => useMethod(method, { method: httpMethod }));
  return request.submit(params).finally(() => scope.stop());
};

/** The reply of a submit, or null when a newer request replaced it. */
export const unlessAborted = (request) =>
  request.catch((error) => {
    if (error?.name === "AbortError") return null;
    throw error;
  });
