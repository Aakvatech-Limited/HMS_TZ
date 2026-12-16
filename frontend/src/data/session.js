import router from "@/router";
import { useCall } from "frappe-ui";
import { computed, reactive } from "vue";

import { useMethod } from "./api";
import { userResource } from "./user";

export function sessionUser() {
  const cookies = new URLSearchParams(document.cookie.split("; ").join("&"));
  let _sessionUser = cookies.get("user_id");
  if (_sessionUser === "Guest") {
    _sessionUser = null;
  }
  return _sessionUser;
}

export const session = reactive({
  // Frappe logs in only on the v1 path, which has no `data` in its reply.
  login: useCall({
    url: "/api/method/login",
    method: "POST",
    immediate: false,
    onSuccess(data) {
      userResource.reload();
      session.user = sessionUser();
      session.login.reset();
      router.replace(data?.default_route || "/");
    },
  }),
  logout: useMethod("logout", {
    onSuccess() {
      // A full load of the website login page, not the frappe-ui one.
      window.location.href = "/login";
    },
  }),
  user: sessionUser(),
  isLoggedIn: computed(() => !!session.user),
});
