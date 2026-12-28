/* ==========================================================================
   Parlour (LSAMS) Core Progressive-Enhancement JavaScript
   No frameworks, no business logic — UI behaviors only.
   ========================================================================== */

(function () {
  "use strict";

  function initSidebarDrawer() {
    var toggles = document.querySelectorAll("[data-sidebar-toggle]");
    var sidebar = document.querySelector("[data-sidebar]");
    var backdrop = document.querySelector("[data-sidebar-backdrop]");
    if (!sidebar || toggles.length === 0) return;

    function setOpen(isOpen) {
      sidebar.classList.toggle("is-open", isOpen);
      if (backdrop) backdrop.classList.toggle("is-open", isOpen);
      document.body.classList.toggle("has-drawer-open", isOpen);
      toggles.forEach(function (btn) {
        btn.setAttribute("aria-expanded", String(isOpen));
      });
    }

    toggles.forEach(function (btn) {
      btn.addEventListener("click", function () {
        setOpen(!sidebar.classList.contains("is-open"));
      });
    });

    if (backdrop) {
      backdrop.addEventListener("click", function () {
        setOpen(false);
      });
    }

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && sidebar.classList.contains("is-open")) {
        setOpen(false);
      }
    });
  }

  function initAccordions() {
    var triggers = document.querySelectorAll("[data-accordion-trigger]");
    triggers.forEach(function (trigger) {
      trigger.addEventListener("click", function () {
        var expanded = trigger.getAttribute("aria-expanded") === "true";
        var panelId = trigger.getAttribute("aria-controls");
        var panel = panelId ? document.getElementById(panelId) : null;

        trigger.setAttribute("aria-expanded", String(!expanded));
        if (panel) {
          panel.hidden = expanded;
        }
      });
    });
  }

  function initDismissButtons() {
    document.querySelectorAll("[data-dismiss]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var selector = btn.getAttribute("data-dismiss");
        var target = selector ? btn.closest(selector) : btn.parentElement;
        if (target) target.remove();
      });
    });
  }

  function initPrintButtons() {
    document.querySelectorAll("[data-print]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        window.print();
      });
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    initSidebarDrawer();
    initAccordions();
    initDismissButtons();
    initPrintButtons();
  });
})();
