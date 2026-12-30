/**
 * Setup screens of the sidebar, grouped by area. A screen with a step is done when that setup step is
 * done; the HMS TZ Setting screen is done when every settings group is complete. A screen of a service
 * is listed only once a first record of the service exists, which Review and create makes.
 */
export const SETUP_GROUPS = [
  {
    label: "Settings",
    screens: [
      {
        label: "HMS TZ Setting",
        route: "Setup",
        icon: "lucide-settings",
        step: "HMS TZ Setting",
      },
      {
        label: "Email accounts",
        route: "EmailAccounts",
        icon: "lucide-mail",
        step: "Email Account",
      },
    ],
  },
  {
    label: "Clinic",
    screens: [
      {
        label: "Service Units",
        route: "ServiceUnit",
        icon: "lucide-grid",
        step: "Healthcare Service Unit",
      },
      {
        label: "Practitioners",
        route: "Doctors",
        icon: "lucide-users",
        step: "Healthcare Practitioner",
      },
      {
        label: "Visit types",
        route: "VisitTypes",
        icon: "lucide-calendar",
        step: "Appointment Type",
      },
      {
        label: "Medical departments",
        route: "MedicalDepartments",
        icon: "lucide-building",
        step: "Medical Department",
      },
    ],
  },
  {
    label: "Billing",
    screens: [
      {
        label: "Price lists",
        route: "PriceLists",
        icon: "lucide-tags",
        step: "Price List",
      },
      {
        label: "Modes of payment",
        route: "ModesOfPayment",
        icon: "lucide-credit-card",
        step: "Mode of Payment",
      },
      {
        label: "POS profiles",
        route: "POSProfiles",
        icon: "lucide-shopping-cart",
        step: "POS Profile",
      },
    ],
  },
  {
    label: "Staff",
    screens: [
      {
        label: "Users",
        route: "Users",
        icon: "lucide-user-plus",
        step: "User",
      },
      {
        label: "User permissions",
        route: "UserPermissions",
        icon: "lucide-lock",
        step: "User Permission",
      },
    ],
  },
  {
    label: "Insurance",
    screens: [
      {
        label: "Insurers",
        route: "InsuranceCompanies",
        icon: "lucide-shield",
        step: "Healthcare Insurance Company",
      },
      {
        label: "Plans",
        route: "CoveragePlans",
        icon: "lucide-file-text",
        step: "Healthcare Insurance Coverage Plan",
      },
      {
        label: "Coverages",
        route: "Coverages",
        icon: "lucide-check-square",
        step: "Healthcare Service Insurance Coverage",
      },
      {
        label: "Insurer codes",
        route: "InsurerCodes",
        icon: "lucide-link",
        step: "Item Customer Detail",
      },
    ],
  },
  {
    label: "NHIF",
    screens: [
      { label: "NHIF schemes", route: "NHIFSchemes", icon: "lucide-layers" },
      { label: "NHIF items", route: "NHIFItems", icon: "lucide-package" },
      {
        label: "NHIF templates",
        route: "NHIFTemplates",
        icon: "lucide-git-merge",
        reviewCount: "nhif_templates_to_review",
      },
      {
        label: "NHIF updates",
        route: "NHIFUpdates",
        icon: "lucide-refresh-cw",
      },
    ],
  },
  {
    label: "Jubilee",
    screens: [
      {
        label: "Jubilee updates",
        route: "JubileeUpdates",
        icon: "lucide-rotate-cw",
      },
    ],
  },
  {
    label: "Templates",
    screens: [
      {
        label: "Review and create",
        route: "ReviewCreate",
        icon: "lucide-list-checks",
      },
      {
        label: "Consultations",
        route: "ConsultationItems",
        icon: "lucide-stethoscope",
        service: "Consultation",
      },
      {
        label: "Labs",
        route: "LabTemplates",
        icon: "lucide-droplet",
        service: "Lab Test Template",
      },
      {
        label: "Radiologies",
        route: "RadiologyTemplates",
        icon: "lucide-aperture",
        service: "Radiology Examination Template",
      },
      {
        label: "Procedures",
        route: "ProcedureTemplates",
        icon: "lucide-scissors",
        service: "Clinical Procedure Template",
      },
      {
        label: "Therapies",
        route: "TherapyTypes",
        icon: "lucide-heart",
        service: "Therapy Type",
      },
      {
        label: "Medications",
        route: "Medications",
        icon: "lucide-thermometer",
        service: "Medication",
      },
    ],
  },
];

const SETTINGS_STEP = "HMS TZ Setting";

/** The screens of the services, in the order Review and create offers them. */
export const SERVICE_SCREENS = SETUP_GROUPS.flatMap((group) =>
  group.screens.filter((screen) => screen.service)
);

/** Whether the sidebar lists the screen; a service screen waits for the first record of its service. */
export const isScreenOpen = (screen, navigation) =>
  !screen.service || Boolean(navigation?.created?.[screen.service]);

/** "done" or "todo" for a screen with a setup step, null for a screen without one. */
export const getScreenStatus = (screen, navigation) => {
  if (screen.service) return "done";
  if (!screen.step) return null;
  const isDone =
    screen.step === SETTINGS_STEP
      ? navigation.settings_complete
      : navigation.steps.some(
          (step) => step.document_type === screen.step && step.completed
        );
  return isDone ? "done" : "todo";
};

/** The sidebar groups with each screen's status and the count it waits on for review. */
export const getNavigationGroups = (navigation) =>
  SETUP_GROUPS.map((group) => ({
    ...group,
    screens: group.screens
      .filter((screen) => isScreenOpen(screen, navigation))
      .map((screen) => ({
        ...screen,
        status: navigation ? getScreenStatus(screen, navigation) : null,
        toReview: (navigation && navigation[screen.reviewCount]) || 0,
      })),
  }));

/** Label of the Run setup button, for example "Run setup · 14 of 19 done". */
export const getRunLabel = (navigation) => {
  const steps = navigation?.run_steps || [];
  if (!steps.length) return "Run setup";
  const done = steps.filter((status) => status === "Done").length;
  return `Run setup · ${done} of ${steps.length} done`;
};
