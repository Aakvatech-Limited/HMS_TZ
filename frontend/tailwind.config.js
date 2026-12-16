import preset, { content } from "frappe-ui/tailwind";
import { readFileSync } from "node:fs";

const departmentIcons = JSON.parse(
  readFileSync(
    new URL(
      "../hms_tz/patches/custom_fields/medical_department_icons.json",
      import.meta.url
    )
  )
);

/** @type {import('tailwindcss').Config} */
export default {
  presets: [preset],
  content: [...content, "./index.html", "./src/**/*.{vue,js,ts,jsx,tsx}"],
  // Medical Department icons come from the database, so their classes are not in the sources.
  safelist: departmentIcons.map((icon) => `lucide-${icon}`),
};
