document.addEventListener("DOMContentLoaded", () => {
  const navToggle = document.getElementById("msNavToggle");
  const sidebar = document.getElementById("msSidebar");
  const backdrop = document.getElementById("msNavBackdrop");
  const closeBtn = document.getElementById("msSidebarClose");

  const profileMenu = document.getElementById("msProfileMenu");
  const profileTrigger = document.getElementById("msProfileTrigger");

  const setDrawerOpen = (open) => {
    if (!sidebar) return;
    sidebar.classList.toggle("is-open", open);
    if (backdrop) {
      backdrop.classList.toggle("is-open", open);
    }
    if (navToggle) {
      navToggle.setAttribute("aria-expanded", String(open));
    }
    document.body.style.overflow = open && window.innerWidth < 992 ? "hidden" : "";
  };

  if (navToggle && sidebar) {
    navToggle.addEventListener("click", (event) => {
      event.stopPropagation();
      const isOpen = !sidebar.classList.contains("is-open");
      setDrawerOpen(isOpen);
    });
  }

  if (closeBtn) {
    closeBtn.addEventListener("click", () => setDrawerOpen(false));
  }

  if (backdrop) {
    backdrop.addEventListener("click", () => setDrawerOpen(false));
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
    trigger.addEventListener("click", () => {
      const group = trigger.closest(".ms-nav-group");
      if (!group) return;
      const isOpen = group.classList.toggle("is-open");
      trigger.setAttribute("aria-expanded", String(isOpen));
    });
  });

  // Close mobile drawer when tapping a navigation link
  sidebar?.querySelectorAll("a").forEach((link) => {
    link.addEventListener("click", () => {
      if (window.innerWidth < 992) {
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
      }
      if (profileMenu?.classList.contains("is-open")) {
        profileMenu.classList.remove("is-open");
        profileTrigger?.setAttribute("aria-expanded", "false");
      }
    }
  });

  window.addEventListener("resize", () => {
    if (window.innerWidth >= 992) {
      setDrawerOpen(false);
    }
  });
});