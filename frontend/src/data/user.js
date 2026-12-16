import router from "@/router";
import { errorType } from "@/composables/dialogError";
import { useMethod } from "./api";

export const userResource = useMethod("frappe.auth.get_logged_user", {
  method: "GET",
  onError(error) {
    if (errorType(error) === "AuthenticationError") {
      console.error("Authentication error:", error);
      router.push({ name: "LoginPage" });
    }
  },
});
