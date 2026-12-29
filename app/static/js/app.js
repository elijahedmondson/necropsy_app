/* Animal picker: type-ahead lookup by mouse ID, tattoo or cage card. */
(function () {
  "use strict";

  function debounce(fn, wait) {
    var timer = null;
    return function () {
      var args = arguments, self = this;
      clearTimeout(timer);
      timer = setTimeout(function () { fn.apply(self, args); }, wait);
    };
  }

  function escapeHtml(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function setup(root) {
    var input = root.querySelector("[data-picker-input]");
    var hidden = root.querySelector("[data-picker-value]");
    var list = root.querySelector("[data-picker-results]");
    var chosen = root.querySelector("[data-picker-chosen]");
    if (!input || !hidden || !list) return;

    var aliveOnly = root.getAttribute("data-alive-only") === "1";
    var items = [];
    var active = -1;

    function close() {
      list.innerHTML = "";
      list.style.display = "none";
      active = -1;
    }

    function choose(item) {
      hidden.value = item.id;
      input.value = "";
      if (chosen) {
        chosen.innerHTML =
          '<strong>Mouse ' + escapeHtml(item.label) + "</strong> &middot; " +
          escapeHtml(item.sex) +
          (item.group ? " &middot; " + escapeHtml(item.group) : "") +
          (item.age ? " &middot; " + escapeHtml(item.age) + " days" : "") +
          ' <button type="button" class="btn small" data-picker-clear>Change</button>';
        chosen.style.display = "block";
      }
      input.style.display = "none";
      close();
      root.dispatchEvent(new CustomEvent("picker:chosen", { detail: item }));
    }

    function render() {
      if (!items.length) {
        list.innerHTML = '<div class="picker-empty">No match</div>';
        list.style.display = "block";
        return;
      }
      list.innerHTML = items.map(function (item, index) {
        return (
          '<button type="button" class="picker-item' + (index === active ? " active" : "") +
          '" data-index="' + index + '">' +
          "<strong>" + escapeHtml(item.label) + "</strong>" +
          '<span class="picker-meta">' + escapeHtml(item.sex) +
          (item.group ? " &middot; " + escapeHtml(item.group) : "") +
          (item.cage ? " &middot; cage " + escapeHtml(item.cage) : "") +
          (item.status !== "alive" ? ' &middot; <em>' + escapeHtml(item.status) + "</em>" : "") +
          "</span></button>"
        );
      }).join("");
      list.style.display = "block";
    }

    var search = debounce(function () {
      var term = input.value.trim();
      if (!term) { close(); return; }
      var url = "/animals/search?q=" + encodeURIComponent(term) +
        (aliveOnly ? "&alive_only=1" : "");
      fetch(url, { credentials: "same-origin" })
        .then(function (r) { return r.ok ? r.json() : []; })
        .then(function (data) { items = data; active = data.length ? 0 : -1; render(); })
        .catch(function () { close(); });
    }, 160);

    input.addEventListener("input", search);

    input.addEventListener("keydown", function (event) {
      if (list.style.display !== "block") return;
      if (event.key === "ArrowDown") {
        event.preventDefault();
        active = Math.min(active + 1, items.length - 1);
        render();
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        active = Math.max(active - 1, 0);
        render();
      } else if (event.key === "Enter") {
        if (active >= 0 && items[active]) { event.preventDefault(); choose(items[active]); }
      } else if (event.key === "Escape") {
        close();
      }
    });

    list.addEventListener("click", function (event) {
      var button = event.target.closest("[data-index]");
      if (!button) return;
      var item = items[parseInt(button.getAttribute("data-index"), 10)];
      if (item) choose(item);
    });

    root.addEventListener("click", function (event) {
      if (!event.target.closest("[data-picker-clear]")) return;
      hidden.value = "";
      if (chosen) { chosen.style.display = "none"; chosen.innerHTML = ""; }
      input.style.display = "";
      input.value = "";
      input.focus();
    });

    document.addEventListener("click", function (event) {
      if (!root.contains(event.target)) close();
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("[data-picker]").forEach(setup);

    /* Select-all helper for batch tables. */
    document.querySelectorAll("[data-check-all]").forEach(function (master) {
      var scope = document.querySelector(master.getAttribute("data-check-all"));
      if (!scope) return;
      master.addEventListener("change", function () {
        scope.querySelectorAll('input[type=checkbox]').forEach(function (box) {
          if (!box.disabled) box.checked = master.checked;
        });
      });
    });

    /* Organ checklist: reveal the note field when an organ is ticked abnormal. */
    document.querySelectorAll("[data-organ-toggle]").forEach(function (box) {
      box.addEventListener("change", function () {
        var item = box.closest(".organ-item");
        if (!item) return;
        var note = item.querySelector(".organ-note");
        item.classList.toggle("flagged", box.checked);
        if (!note) return;
        if (box.checked) {
          note.hidden = false;
          note.focus();
        } else if (!note.value.trim()) {
          note.hidden = true;
        }
      });
    });

    /* Confirm destructive actions marked with data-confirm. */
    document.querySelectorAll("[data-confirm]").forEach(function (form) {
      form.addEventListener("submit", function (event) {
        if (!window.confirm(form.getAttribute("data-confirm"))) event.preventDefault();
      });
    });
  });
})();
