/* ==========================================================================
   Parlour (LSAMS) Accessible Confirmation Modal for Destructive POST Forms
   Usage: add data-confirm="Are you sure?" to any <form> or <button>.
   Falls back gracefully to native form submission if JS is disabled.
   ========================================================================== */

(function () {
  "use strict";

  document.addEventListener("DOMContentLoaded", function () {
    var modal = document.getElementById("parlour-confirm-modal");
    if (!modal) return;

    var messageEl = modal.querySelector("[data-confirm-message]");
    var acceptBtn = modal.querySelector("[data-confirm-accept]");
    var cancelBtns = modal.querySelectorAll("[data-confirm-cancel]");
    var pendingForm = null;

    function openModal(message, form) {
      pendingForm = form;
      if (messageEl) messageEl.textContent = message;
      modal.hidden = false;
      modal.setAttribute("aria-hidden", "false");
      if (acceptBtn) acceptBtn.focus();
    }

    function closeModal() {
      modal.hidden = true;
      modal.setAttribute("aria-hidden", "true");
      pendingForm = null;
    }

    document.querySelectorAll("form[data-confirm]").forEach(function (form) {
      form.addEventListener("submit", function (event) {
        if (form.dataset.confirmBypass === "true") {
          form.dataset.confirmBypass = "false";
          return;
        }
        event.preventDefault();
        openModal(form.getAttribute("data-confirm") || "Confirm this action?", form);
      });
    });

    if (acceptBtn) {
      acceptBtn.addEventListener("click", function () {
        if (!pendingForm) return;
        var formToSubmit = pendingForm;
        formToSubmit.dataset.confirmBypass = "true";
        closeModal();
        formToSubmit.submit();
      });
    }

    cancelBtns.forEach(function (btn) {
      btn.addEventListener("click", closeModal);
    });

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && !modal.hidden) {
        closeModal();
      }
    });
  });
})();
