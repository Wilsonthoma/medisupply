document.addEventListener("DOMContentLoaded", () => {
  const navToggle = document.getElementById("msNavToggle");
  const sidebar = document.getElementById("msSidebar");
  const backdrop = document.getElementById("msNavBackdrop");
  const closeBtn = document.getElementById("msSidebarClose");

  const profileMenu = document.getElementById("msProfileMenu");
  const profileTrigger = document.getElementById("msProfileTrigger");

  const isMobileViewport = () => window.innerWidth < 992;

  const setDrawerOpen = (open) => {
    if (!sidebar) return;
    const shouldOpen = Boolean(open) && isMobileViewport();

    sidebar.classList.toggle("is-open", shouldOpen);
    if (backdrop) {
      backdrop.classList.toggle("is-open", shouldOpen);
      backdrop.setAttribute("aria-hidden", String(!shouldOpen));
    }
    if (navToggle) {
      navToggle.setAttribute("aria-expanded", String(shouldOpen));
    }
    document.body.style.overflow = shouldOpen ? "hidden" : "";
  };

  // Ensure initial mobile drawer state is closed on load
  setDrawerOpen(false);

  if (navToggle && sidebar) {
    navToggle.addEventListener("click", (event) => {
      event.preventDefault();
      event.stopPropagation();
      const isOpen = sidebar.classList.contains("is-open");
      setDrawerOpen(!isOpen);
    });
  }

  if (closeBtn) {
    closeBtn.addEventListener("click", (event) => {
      event.preventDefault();
      setDrawerOpen(false);
      navToggle?.focus();
    });
  }

  if (backdrop) {
    backdrop.addEventListener("click", () => {
      setDrawerOpen(false);
    });
  }

  // Expand active sidebar group by default on load
  document.querySelectorAll(".ms-nav-group.is-active").forEach((group) => {
    group.classList.add("is-open");
    const trigger = group.querySelector(".ms-nav-trigger");
    if (trigger) {
      trigger.setAttribute("aria-expanded", "true");
    }
  });

  // Toggle sidebar dropdown groups on click / tap
  document.querySelectorAll(".ms-nav-trigger").forEach((trigger) => {
    trigger.addEventListener("click", (event) => {
      event.preventDefault();
      const group = trigger.closest(".ms-nav-group");
      if (!group) return;
      const isOpen = group.classList.toggle("is-open");
      trigger.setAttribute("aria-expanded", String(isOpen));
    });
  });

  // Close mobile drawer when tapping a navigation link
  sidebar?.querySelectorAll("a").forEach((link) => {
    link.addEventListener("click", () => {
      if (isMobileViewport()) {
        setDrawerOpen(false);
      }
    });
  });

  // Profile dropdown toggle
  if (profileMenu && profileTrigger) {
    profileTrigger.addEventListener("click", (event) => {
      event.stopPropagation();
      const isOpen = profileMenu.classList.toggle("is-open");
      profileTrigger.setAttribute("aria-expanded", String(isOpen));
    });

    document.addEventListener("click", (event) => {
      if (!profileMenu.contains(event.target)) {
        profileMenu.classList.remove("is-open");
        profileTrigger.setAttribute("aria-expanded", "false");
      }
    });
  }

  // Dismiss alert banners
  document.querySelectorAll(".ms-alert-close").forEach((btn) => {
    btn.addEventListener("click", () => {
      const alertEl = btn.closest(".ms-alert");
      if (alertEl) {
        alertEl.remove();
      }
    });
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      if (sidebar?.classList.contains("is-open")) {
        setDrawerOpen(false);
        navToggle?.focus();
      }
      if (profileMenu?.classList.contains("is-open")) {
        profileMenu.classList.remove("is-open");
        profileTrigger?.setAttribute("aria-expanded", "false");
      }
    }
  });

  window.addEventListener("resize", () => {
    if (!isMobileViewport()) {
      setDrawerOpen(false);
    }
  });
});