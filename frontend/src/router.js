import { userResource } from "@/data/user";
import { call } from "frappe-ui";
import { START_LOCATION, createRouter, createWebHistory } from "vue-router";
import { session } from "./data/session";

const routes = [
  {
    path: "/",
    name: "Home",
    component: () => import("@/pages/Home.vue"),
  },
  {
    path: "/appointments",
    name: "Appointments",
    component: () => import("@/pages/Appointments.vue"),
  },
  {
    path: "/nurse-roster",
    name: "NurseRoster",
    component: () => import("@/pages/NurseRoster.vue"),
  },
  {
    path: "/ot-roster",
    name: "OTRoster",
    component: () => import("@/pages/OTRoster.vue"),
  },
  {
    path: "/setup",
    name: "Setup",
    component: () => import("@/pages/Setup.vue"),
  },
  {
    path: "/setup/service-units",
    name: "ServiceUnit",
    component: () => import("@/pages/ServiceUnit.vue"),
  },
  {
    path: "/setup/doctors",
    name: "Doctors",
    component: () => import("@/pages/SetupRecords.vue"),
    props: { screen: "doctors" },
  },
  {
    path: "/setup/insurance-companies",
    name: "InsuranceCompanies",
    component: () => import("@/pages/SetupRecords.vue"),
    props: { screen: "insurance_companies" },
  },
  {
    path: "/setup/coverage-plans",
    name: "CoveragePlans",
    component: () => import("@/pages/SetupRecords.vue"),
    props: { screen: "coverage_plans" },
  },
  {
    path: "/setup/visit-types",
    name: "VisitTypes",
    component: () => import("@/pages/SetupRecords.vue"),
    props: { screen: "visit_types" },
  },
  {
    path: "/setup/coverages",
    name: "Coverages",
    component: () => import("@/pages/SetupRecords.vue"),
    props: { screen: "coverages" },
  },
  {
    path: "/setup/insurer-codes",
    name: "InsurerCodes",
    component: () => import("@/pages/SetupRecords.vue"),
    props: { screen: "insurer_codes" },
  },
  {
    path: "/setup/nhif-schemes",
    name: "NHIFSchemes",
    component: () => import("@/pages/SetupRecords.vue"),
    props: { screen: "nhif_schemes" },
  },
  {
    path: "/setup/nhif-updates",
    name: "NHIFUpdates",
    component: () => import("@/pages/SetupRecords.vue"),
    props: { screen: "nhif_updates" },
  },
  {
    path: "/setup/jubilee-updates",
    name: "JubileeUpdates",
    component: () => import("@/pages/SetupRecords.vue"),
    props: { screen: "jubilee_updates" },
  },
  {
    path: "/setup/nhif-items",
    name: "NHIFItems",
    component: () => import("@/pages/SetupRecords.vue"),
    props: { screen: "nhif_items" },
  },
  {
    path: "/setup/lab-templates",
    name: "LabTemplates",
    component: () => import("@/pages/SetupRecords.vue"),
    meta: { service: "Lab Test Template" },
    props: { screen: "lab_templates" },
  },
  {
    path: "/setup/radiology-templates",
    name: "RadiologyTemplates",
    component: () => import("@/pages/SetupRecords.vue"),
    meta: { service: "Radiology Examination Template" },
    props: { screen: "radiology_templates" },
  },
  {
    path: "/setup/procedure-templates",
    name: "ProcedureTemplates",
    component: () => import("@/pages/SetupRecords.vue"),
    meta: { service: "Clinical Procedure Template" },
    props: { screen: "procedure_templates" },
  },
  {
    path: "/setup/therapy-types",
    name: "TherapyTypes",
    component: () => import("@/pages/SetupRecords.vue"),
    meta: { service: "Therapy Type" },
    props: { screen: "therapy_types" },
  },
  {
    path: "/setup/medications",
    name: "Medications",
    component: () => import("@/pages/SetupRecords.vue"),
    meta: { service: "Medication" },
    props: { screen: "medications" },
  },
  {
    path: "/setup/consultation-items",
    name: "ConsultationItems",
    component: () => import("@/pages/SetupRecords.vue"),
    meta: { service: "Consultation" },
    props: { screen: "consultation_items" },
  },
  {
    path: "/setup/review-and-create",
    name: "ReviewCreate",
    component: () => import("@/pages/ReviewCreate.vue"),
  },
  {
    path: "/setup/nhif-templates",
    name: "NHIFTemplates",
    component: () => import("@/pages/SetupRecords.vue"),
    props: { screen: "nhif_templates" },
  },
  {
    path: "/setup/price-lists",
    name: "PriceLists",
    component: () => import("@/pages/SetupRecords.vue"),
    props: { screen: "price_lists" },
  },
  {
    path: "/setup/modes-of-payment",
    name: "ModesOfPayment",
    component: () => import("@/pages/SetupRecords.vue"),
    props: { screen: "modes_of_payment" },
  },
  {
    path: "/setup/pos-profiles",
    name: "POSProfiles",
    component: () => import("@/pages/SetupRecords.vue"),
    props: { screen: "pos_profiles" },
  },
  {
    path: "/setup/medical-departments",
    name: "MedicalDepartments",
    component: () => import("@/pages/SetupRecords.vue"),
    props: { screen: "medical_departments" },
  },
  {
    path: "/setup/users",
    name: "Users",
    component: () => import("@/pages/SetupRecords.vue"),
    props: { screen: "users" },
  },
  {
    path: "/setup/user-permissions",
    name: "UserPermissions",
    component: () => import("@/pages/SetupRecords.vue"),
    props: { screen: "user_permissions" },
  },
  {
    path: "/setup/email-accounts",
    name: "EmailAccounts",
    component: () => import("@/pages/SetupRecords.vue"),
    props: { screen: "email_accounts" },
  },
  {
    path: "/setup/run",
    name: "SetupRun",
    component: () => import("@/pages/SetupRun.vue"),
  },
  {
    name: "Login",
    path: "/account/login",
    component: () => import("@/pages/Login.vue"),
  },
];

const router = createRouter({
  history: createWebHistory("/frontend"),
  routes,
});

router.beforeEach(async (to, from, next) => {
  let isLoggedIn = session.isLoggedIn;
  try {
    if (userResource.loading) await userResource.promise;
  } catch (error) {
    isLoggedIn = false;
  }

  if (to.name === "Login" && isLoggedIn) {
    next({ name: "Home" });
  } else if (to.name !== "Login" && !isLoggedIn) {
    next({ name: "Login" });
  } else {
    next();
  }
});

/** Opening a setup page without a company selects the default one, or the only one. */
router.beforeEach(async (to, from) => {
  const isSetup = to.path === "/setup" || to.path.startsWith("/setup/");
  if (!isSetup || to.query.company || from !== START_LOCATION) return true;
  if (!session.isLoggedIn) return true;

  try {
    const company = await call("hms_tz.api.setup.get_default_company");
    if (company) {
      return { ...to, query: { ...to.query, company }, replace: true };
    }
  } catch (error) {
    // The company is a convenience: the page still opens and the user selects one.
    console.error("Default company lookup failed", error);
  }
  return true;
});

/** A service screen opens only once its service has a record; before that Review and create makes one. */
router.beforeEach(async (to) => {
  const { service } = to.meta;
  const { company } = to.query;
  if (!service || !company || !session.isLoggedIn) return true;

  try {
    const navigation = await call("hms_tz.api.setup.get_setup_navigation", {
      company,
    });
    if (!navigation.created?.[service]) {
      return { name: "ReviewCreate", query: { company, service } };
    }
  } catch (error) {
    // The page reports its own load errors, such as a missing permission.
    console.error("Setup navigation lookup failed", error);
  }
  return true;
});

export default router;
