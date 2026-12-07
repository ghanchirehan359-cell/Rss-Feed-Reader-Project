document.addEventListener("DOMContentLoaded", function () {
  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (!window.confirm(form.dataset.confirm)) event.preventDefault();
    });
  });

  document.querySelectorAll(".rename-trigger").forEach(function (button) {
    button.addEventListener("click", function () {
      var form = document.getElementById("renameForm");
      var nameInput = document.getElementById("renameName");
      form.action = "/feeds/rename/" + encodeURIComponent(button.dataset.feedId);
      nameInput.value = button.dataset.feedName;
      bootstrap.Modal.getOrCreateInstance(document.getElementById("renameModal")).show();
      nameInput.focus();
    });
  });

  var menuToggle = document.getElementById("menuToggle");
  if (menuToggle) {
    menuToggle.addEventListener("click", function () {
      document.getElementById("sidebar").classList.toggle("open");
    });
  }

  document.querySelectorAll("form.refresh-form, form[action*='refresh-all']").forEach(function (form) {
    form.addEventListener("submit", function () {
      var button = form.querySelector("button");
      if (button) {
        button.disabled = true;
        button.innerHTML = '<span class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span> Refreshing…';
      }
    });
  });
});
