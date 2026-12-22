import { createContext, useContext, useState } from "react";

const LanguageContext = createContext();

const translations = {
  en: {
    dashboard: "Dashboard",
    projects: "Projects",
    schedule: "Schedule",
    cellComposite: "Composite cell",
    cellLeaf: "Leaf cell",
    cellDerivedProgress: "Progress calculated from children",
    cellManual: "Manual",
    cellQuantity: "Quantity",
    cellWeightsIncomplete: "Included weights must total 100%",
    cellChildUnavailable: "Child progress is unavailable",
    cellAwaitingChildren: "Awaiting child cells",
    cellProgressUnavailable: "Progress unavailable",
    cellLegacyProgress: "Stored legacy progress (not counted)",
    cellDirectDisabled: "Direct progress entry is disabled for this method.",
    cellHistoricalOnly: "Historical quantities and reports are read-only and excluded from composite progress.",
    scheduleActivity: "WBS / Activity",
    scheduleDuration: "Duration (workdays)",
    scheduleStartDay: "Relative start day",
    scheduleFinishDay: "Relative finish day",
    schedulePlannedStart: "Planned start",
    schedulePlannedFinish: "Planned finish",
    scheduleActualStart: "Actual start",
    scheduleActualFinish: "Actual finish",
    scheduleProgress: "Progress",
    scheduleReference: "Calendar reference",
    scheduleNoReference: "Not set — calendar offsets cannot be calculated.",
    scheduleCalendarNote: "Day 0 is the first working day on or after the reference; Friday is off.",
    scheduleDataNote: "Read-only. Summary dates and duration come from all child cells. * = day calculated from date. — = unavailable. Leaf stored and calculated offsets may differ.",
    scheduleFromDate: "From date",
    scheduleNoOffset: "No valid offset for date",
    scheduleEmpty: "No activities to display. Add activities in WBS.",
    scheduleExpand: "Expand",
    scheduleCollapse: "Collapse",
    scheduleSummary: "Summary",
    scheduleDerived: "Dates and working-day span calculated from child cells",
    scheduleIncompletePlan: "Child plan incomplete",
    scheduleInvalidPlan: "Invalid planned dates or duration",
    scheduleIncompleteActual: "Actual dates incomplete",
    scheduleInvalidActual: "Invalid actual dates",
    scheduleAwaitingFinish: "Awaiting all actual finishes",
    scheduleStoredValues: "Stored schedule values (historical)",
    scheduleStoredNote: "These preserved values are not authoritative inputs to the derived schedule.",
    scheduleScroll: "Schedule table (scroll horizontally for all columns)",
    resources: "Resources",
    costs: "Costs",
    reports: "Reports",

    management: "MANAGEMENT",
    main: "MAIN",

    administrator: "Administrator",
    systemAdministrator: "System Administrator",

    dashboardTitle: "IPMCS Dashboard",
    dashboardDescription:
      "Integrated Project Management Control System",

    projectOverview: "Project Overview",

    totalProjects: "Projects",
    activeActivities: "Active Activities",
    overallProgress: "Overall Progress",
    spentCost: "Spent Cost",

    activeProjects: "Active Projects",
    planningProjects: "Planning Projects",
    completedProjects: "Completed Projects",
    onHoldProjects: "On Hold Projects",
    projectStatusDistribution: "Project Status Distribution",

    projectsTitle: "Projects",
    projectsDescription: "Manage and monitor your projects",
    newProject: "New Project",
    projectList: "Project List",
    projectsCount: "Projects",
    loadingProjects: "Loading projects...",
    noProjects: "No projects found.",
    noMatchingProjects: "No matching projects found.",
    backendError: "Unable to connect to Backend",

    id: "ID",
    code: "Code",
    projectName: "Project Name",
    projectStartDate: "Project Start Date (calendar reference)",
    projectStartDateHint: "Optional until the actual start is known. Changing this date does not move existing activity dates.",
    description: "Description",
    status: "Status",

    newProjectDescription: "Create a new project",
    cancel: "Cancel",
    saveProject: "Save Project",

    planning: "Planning",
    active: "Active",
    onHold: "On Hold",
    completed: "Completed",

    createProjectError: "Unable to create project",
    saving: "Saving...",

    edit: "Edit",
    delete: "Delete",
    actions: "Actions",

    editProject: "Edit Project",
    editProjectDescription: "Update project information",
    updateProject: "Update Project",

    confirmDelete: "Are you sure you want to delete",
    deleteProjectError: "Unable to delete project",
    updateProjectError: "Unable to update project",

    searchProjects: "Search projects...",
    allStatuses: "All Statuses",
    viewDetails: "View Details",
    projectDetails: "Project Details",
    projectDetailsDescription:"View project information and current status",
    backToProjects: "Back to Projects",
    projectInformation: "Project Information",
    loadingProject: "Loading project...",
    projectNotFound: "Project not found.",
    noDescription: "No description available.",
  },

  fa: {
    dashboard: "داشبورد",
    projects: "پروژه‌ها",
    schedule: "برنامه زمان‌بندی",
    cellComposite: "سلول ترکیبی",
    cellLeaf: "سلول اجرایی",
    cellDerivedProgress: "محاسبه پیشرفت از زیرسلول‌ها",
    cellManual: "دستی",
    cellQuantity: "مقداری",
    cellWeightsIncomplete: "مجموع وزن‌های مؤثر باید ۱۰۰٪ باشد",
    cellChildUnavailable: "پیشرفت زیرسلول نامشخص است",
    cellAwaitingChildren: "در انتظار زیرسلول‌ها",
    cellProgressUnavailable: "پیشرفت نامشخص",
    cellLegacyProgress: "پیشرفت ثبت‌شده قبلی (محاسبه نمی‌شود)",
    cellDirectDisabled: "ورود مستقیم پیشرفت برای این روش غیرفعال است.",
    cellHistoricalOnly: "مقادیر و گزارش‌های قبلی فقط خواندنی‌اند و در پیشرفت سلول ترکیبی لحاظ نمی‌شوند.",
    scheduleActivity: "کد WBS / فعالیت",
    scheduleDuration: "مدت (روز کاری)",
    scheduleStartDay: "روز نسبی شروع",
    scheduleFinishDay: "روز نسبی پایان",
    schedulePlannedStart: "شروع برنامه‌ای",
    schedulePlannedFinish: "پایان برنامه‌ای",
    scheduleActualStart: "شروع واقعی",
    scheduleActualFinish: "پایان واقعی",
    scheduleProgress: "پیشرفت",
    scheduleReference: "مبنای تقویم",
    scheduleNoReference: "تعیین نشده — محاسبه روز نسبی از تاریخ ممکن نیست.",
    scheduleCalendarNote: "روز صفر اولین روز کاری در تاریخ مبنا یا پس از آن است؛ جمعه تعطیل است.",
    scheduleDataNote: "فقط نمایش. تاریخ و مدت سلول‌های ترکیبی از تمام زیرسلول‌ها محاسبه می‌شوند. * = روز محاسبه‌شده از تاریخ. — = ناموجود. اختلاف روز نسبی ذخیره‌شده و محاسبه‌شده در سلول اجرایی نمایش داده می‌شود.",
    scheduleFromDate: "از تاریخ",
    scheduleNoOffset: "تاریخ فاقد روز نسبی معتبر است",
    scheduleEmpty: "فعالیتی برای نمایش وجود ندارد. فعالیت‌ها را در WBS اضافه کنید.",
    scheduleExpand: "باز کردن",
    scheduleCollapse: "بستن",
    scheduleSummary: "خلاصه",
    scheduleDerived: "تاریخ‌ها و مدت روز کاری از زیرسلول‌ها محاسبه می‌شوند",
    scheduleIncompletePlan: "برنامه زیرسلول‌ها ناقص است",
    scheduleInvalidPlan: "تاریخ یا مدت برنامه‌ای نامعتبر",
    scheduleIncompleteActual: "تاریخ‌های واقعی ناقص است",
    scheduleInvalidActual: "تاریخ‌های واقعی نامعتبر",
    scheduleAwaitingFinish: "در انتظار پایان واقعی تمام زیرسلول‌ها",
    scheduleStoredValues: "مقادیر زمان‌بندی ذخیره‌شده (سوابق)",
    scheduleStoredNote: "این مقادیر حفظ شده‌اند و مبنای محاسبه زمان‌بندی ترکیبی نیستند.",
    scheduleScroll: "جدول زمان‌بندی (برای مشاهده همه ستون‌ها به‌صورت افقی پیمایش کنید)",
    resources: "منابع",
    costs: "هزینه‌ها",
    reports: "گزارش‌ها",

    management: "مدیریت",
    main: "اصلی",

    administrator: "مدیر سیستم",
    systemAdministrator: "مدیر سیستم",

    dashboardTitle: "داشبورد IPMCS",
    dashboardDescription:
      "سیستم یکپارچه مدیریت و کنترل پروژه",

    projectOverview: "نمای کلی پروژه",

    totalProjects: "پروژه‌ها",
    activeActivities: "فعالیت‌های در حال اجرا",
    overallProgress: "پیشرفت کلی",
    spentCost: "هزینه مصرف‌شده",

    activeProjects: "پروژه‌های در حال اجرا",
    planningProjects: "پروژه‌های در حال برنامه‌ریزی",
    completedProjects: "پروژه‌های تکمیل‌شده",
    onHoldProjects: "پروژه‌های متوقف‌شده",
    projectStatusDistribution: "توزیع وضعیت پروژه‌ها",

    projectsTitle: "پروژه‌ها",
    projectsDescription: "مدیریت و کنترل پروژه‌ها",
    newProject: "پروژه جدید",
    projectList: "فهرست پروژه‌ها",
    projectsCount: "پروژه",
    loadingProjects: "در حال بارگذاری پروژه‌ها...",
    noProjects: "هیچ پروژه‌ای یافت نشد.",
    noMatchingProjects: "هیچ پروژه منطبقی یافت نشد.",
    backendError: "اتصال به Backend برقرار نیست",

    id: "شناسه",
    code: "کد پروژه",
    projectName: "نام پروژه",
    projectStartDate: "تاریخ شروع واقعی پروژه (مبنای تقویم)",
    projectStartDateHint: "تا مشخص شدن تاریخ شروع واقعی اختیاری است. تغییر آن تاریخ‌های موجود فعالیت‌ها را جابه‌جا نمی‌کند.",
    description: "توضیحات",
    status: "وضعیت",

    newProjectDescription: "ایجاد یک پروژه جدید",
    cancel: "انصراف",
    saveProject: "ذخیره پروژه",

    planning: "برنامه‌ریزی",
    active: "در حال اجرا",
    onHold: "متوقف‌شده",
    completed: "تکمیل‌شده",

    createProjectError: "ایجاد پروژه امکان‌پذیر نیست",
    saving: "در حال ذخیره...",

    edit: "ویرایش",
    delete: "حذف",
    actions: "عملیات",

    editProject: "ویرایش پروژه",
    editProjectDescription: "اطلاعات پروژه را ویرایش کنید",
    updateProject: "به‌روزرسانی پروژه",

    confirmDelete: "آیا از حذف پروژه اطمینان دارید",
    deleteProjectError: "حذف پروژه امکان‌پذیر نیست",
    updateProjectError: "ویرایش پروژه امکان‌پذیر نیست",

    searchProjects: "جستجوی پروژه‌ها...",
    allStatuses: "همه وضعیت‌ها",

    viewDetails: "مشاهده جزئیات",
    projectDetails: "جزئیات پروژه",
    projectDetailsDescription: "مشاهده اطلاعات و وضعیت فعلی پروژه",
    backToProjects: "بازگشت به پروژه‌ها",
    projectInformation: "اطلاعات پروژه",
    loadingProject: "در حال بارگذاری پروژه...",
    projectNotFound: "پروژه موردنظر یافت نشد.",
    noDescription: "توضیحاتی برای این پروژه ثبت نشده است.",
  },
};

export function LanguageProvider({ children }) {
  const [language, setLanguage] = useState(() => {
    return localStorage.getItem("ipmcs-language") || "en";
  });

  const direction = language === "fa" ? "rtl" : "ltr";

  const changeLanguage = (newLanguage) => {
    setLanguage(newLanguage);
    localStorage.setItem("ipmcs-language", newLanguage);
  };

  const t = (key) => {
    return translations[language][key] || key;
  };

  return (
    <LanguageContext.Provider
      value={{
        language,
        setLanguage: changeLanguage,
        direction,
        t,
      }}
    >
      {children}
    </LanguageContext.Provider>
  );
}

export function useLanguage() {
  return useContext(LanguageContext);
}