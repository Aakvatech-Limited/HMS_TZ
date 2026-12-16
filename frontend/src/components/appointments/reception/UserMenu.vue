<template>
  <!-- Opens beside the avatar, so releasing the click never lands on an item. -->
  <Dropdown :options="options" side="right" align="end" :offset="8">
    <template #default>
      <button
        type="button"
        class="flex items-center gap-2 rounded-6 px-1.5 py-1 hover:bg-surface-gray-2"
        :title="user.data?.full_name || session.user"
      >
        <Avatar
          :label="user.data?.full_name || session.user"
          :image="user.data?.user_image"
          size="md"
        />
        <span class="max-w-40 truncate text-sm-medium text-ink-gray-8">
          {{ user.data?.full_name || session.user }}
        </span>
      </button>
    </template>
  </Dropdown>
</template>

<script setup>
import { computed } from "vue";
import { Avatar, Dropdown, createResource } from "frappe-ui";
import { session } from "@/data/session";

const user = createResource({
  url: "frappe.client.get_value",
  params: {
    doctype: "User",
    filters: session.user,
    fieldname: ["full_name", "user_image"],
  },
  auto: true,
});

const options = computed(() => [
  {
    group: user.data?.full_name || session.user || "",
    options: [
      { label: session.user || "", icon: "lucide-mail", disabled: true },
      {
        label: "Switch to Desk",
        icon: "lucide-app-window",
        onClick: () => (window.location.href = "/app"),
      },
      {
        label: "Logout",
        icon: "lucide-log-out",
        onClick: () => session.logout.submit(),
      },
    ],
  },
]);
</script>
