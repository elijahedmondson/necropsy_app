/* Interactivity for the demonstration walkthrough.
 *
 * Placeholders (__FIELDS__, __ROWS__, __GROUPS__, __DEFAULT__) are filled in
 * by tools/build_demo.py. The cohort is synthetic; see tools/synthetic_cohort.py.
 */
(function () {
  "use strict";
  var FIELDS = __FIELDS__, ROWS = __ROWS__, GROUPS = __GROUPS__;
  var DEFAULT_ID = __DEFAULT__;
  var IX = {}; FIELDS.forEach(function (f, i) { IX[f] = i; });

  var TATTOO = {A:10,F:11,G:12,H:13,K:14,N:15,P:16,T:17,V:18,X:19,Y:20,Z:21};
  function decodeTattoo(t) {
    t = (t || "").toUpperCase().replace(/\s/g, "");
    if (/^\d+$/.test(t)) return parseInt(t, 10);
    var p = t.charAt(0), rest = t.slice(1);
    if (TATTOO[p] && /^\d{1,2}$/.test(rest)) return TATTOO[p] * 100 + parseInt(rest, 10);
    return null;
  }
  function esc(v) {
    return String(v == null ? "" : v).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function g(r, f) { return r[IX[f]]; }
  function sexFull(r) { return g(r, "sex") === "F" ? "Female" : "Male"; }
  function label(r) { return g(r, "id") == null ? "[no ID]" : String(g(r, "id")); }
  function dmy(iso) {
    if (!iso) return "";
    var p = iso.split("-");
    var M = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
    return parseInt(p[2], 10) + " " + M[parseInt(p[1], 10) - 1] + " " + p[0];
  }
  var TODAY = new Date("2027-03-14T00:00:00");
  function days(iso, to) {
    if (!iso) return null;
    var a = new Date(iso + "T00:00:00"), b = to ? new Date(to + "T00:00:00") : TODAY;
    return Math.round((b - a) / 86400000);
  }
  function ageOf(r) {
    return g(r, "st") === "alive" ? days(g(r, "dob")) : days(g(r, "dob"), g(r, "dd"));
  }

  var state = {q:"", sex:"", group:"", status:"", satellite:"",
               sort:"id", dir:"asc", page:1, sel:null};
  var PER = 50;

  function matches(r) {
    if (state.sex && sexFull(r) !== state.sex) return false;
    if (state.group && g(r, "grp") !== state.group) return false;
    if (state.status) {
      if (state.status === "on study") { if (g(r, "st") !== "alive") return false; }
      else if (g(r, "st") !== state.status) return false;
    }
    if (state.satellite) return false;      /* none assigned in the demo */
    var q = state.q.trim().toLowerCase();
    if (!q) return true;
    var id = g(r, "id"), num = decodeTattoo(q);
    if (id != null) {
      if (String(id) === q) return true;
      if (num != null && id === num) return true;
      if (String(id).indexOf(q) === 0) return true;
    }
    return ["cage","fam","cmt","coat","ear"].some(function (f) {
      return String(g(r, f) || "").toLowerCase().indexOf(q) >= 0;
    });
  }

  function exactId(q) {
    q = (q || "").trim();
    if (!q) return null;
    return /^\d+$/.test(q) ? parseInt(q, 10) : decodeTattoo(q);
  }

  function sorted(list) {
    var k = state.sort, s = state.dir === "desc" ? -1 : 1;
    var key = {id:"id", dob:"dob", death:"dd", cage:"cage", status:"st"}[k] || "id";
    return list.slice().sort(function (a, b) {
      var x = g(a, key), y = g(b, key);
      if (x == null && y == null) return 0;
      if (x == null) return 1;
      if (y == null) return -1;
      if (typeof x === "number" && typeof y === "number") return (x - y) * s;
      return String(x).localeCompare(String(y)) * s;
    });
  }

  function renderList() {
    var sec = document.getElementById("sec-02-animals");
    if (!sec) return;
    var tbody = sec.querySelector("tbody");
    var hits = sorted(ROWS.filter(matches));
    var want = exactId(state.q);
    if (want != null) {
      var at = hits.findIndex(function (r) { return g(r, "id") === want; });
      if (at > 0) hits.unshift(hits.splice(at, 1)[0]);
    }
    var pages = Math.max(1, Math.ceil(hits.length / PER));
    if (state.page > pages) state.page = pages;
    var slice = hits.slice((state.page - 1) * PER, state.page * PER);

    tbody.innerHTML = slice.length ? slice.map(function (r) {
      var st = g(r, "st"), age = ageOf(r);
      var badge = st === "alive" ? '<span class="badge ok">alive</span>'
        : st === "excluded" ? '<span class="badge plain">excluded</span>'
        : '<span class="badge warn">' + esc(st) + "</span>";
      var nec = (st === "dead" || st === "euthanized")
        ? '<a class="small" data-go="04">start</a>' : "";
      return '<tr data-pick="' + ROWS.indexOf(r) + '"' +
        (st === "excluded" ? ' class="row-muted"' : "") + ">" +
        "<td><strong>" + esc(label(r)) + "</strong></td>" +
        "<td>" + sexFull(r) + "</td>" +
        "<td>" + esc(g(r, "grp")) + "</td>" +
        '<td class="nowrap">' + dmy(g(r, "dob")) + "</td>" +
        '<td class="num">' + (age == null ? "" : age) + "</td>" +
        '<td class="mono">' + esc(g(r, "cage")) + "</td>" +
        '<td class="small muted">' + esc(g(r, "coat")) +
          (g(r, "ear") ? " / " + esc(g(r, "ear")) : "") + "</td>" +
        "<td>" + badge + "</td>" +
        '<td class="nowrap small">' + dmy(g(r, "dd")) + "</td>" +
        "<td>" + nec + "</td>" +
        '<td class="right"><a class="small">open</a></td></tr>';
    }).join("")
      : '<tr><td colspan="11" class="table-empty">No animals match those filters.</td></tr>';

    var head = sec.querySelector(".page-head .sub");
    if (head) head.textContent = hits.length.toLocaleString() +
      " record" + (hits.length === 1 ? "" : "s") + " matching";
    var foot = sec.querySelector(".panel-foot.pager");
    if (foot) foot.innerHTML =
      "<div>Page " + state.page + " of " + pages + " &middot; " +
      hits.length.toLocaleString() + " records</div>" +
      '<div class="links">' +
      (state.page > 1 ? '<button class="btn small" data-page="' + (state.page - 1) +
        '">Previous</button> ' : "") +
      (state.page < pages ? '<button class="btn small" data-page="' + (state.page + 1) +
        '">Next</button>' : "") + "</div>";
  }

  function renderRecord(r) {
    var sec = document.getElementById("sec-03-animal");
    if (!sec) return;
    var st = g(r, "st"), age = ageOf(r), grp = GROUPS[g(r, "grp")] || {};
    var dead = st === "dead" || st === "euthanized";
    var warn = "";
    if (g(r, "id") == null) warn += '<div class="msg warn">This animal has no Mouse ID. ' +
      "It is imported anyway so that it stays in the study denominator.</div>";
    if (st === "excluded") warn += '<div class="msg warn"><strong>Excluded from the ' +
      "study.</strong> " + esc(g(r, "cmt") || "No reason recorded.") + "</div>";

    function row(dt, dd) { return "<dt>" + dt + "</dt><dd>" + dd + "</dd>"; }
    var dl = row("Status", (st === "alive" ? '<span class="badge ok">alive</span>'
        : '<span class="badge warn">' + esc(st) + "</span>") +
        (g(r, "dt") ? " &middot; " + esc(g(r, "dt")) : ""))
      + row("Date of birth", dmy(g(r, "dob")) || "not recorded")
      + row(st === "alive" ? "Age today" : "Age at death",
            age == null ? "not known" : age + " days" +
            (st === "alive" && age < 800
              ? ' <span class="muted small">(' + (800 - age) +
                " to the 800 day endpoint)</span>"
              : st === "alive"
                ? ' <span class="badge warn">past the 800 day endpoint</span>' : ""))
      + (g(r, "dd") ? row("Date of death", dmy(g(r, "dd"))) : "")
      + row("Family", esc(g(r, "fam") || "-") +
            ' <span class="muted small">gen ' + esc(g(r, "gen") || "?") + "</span>")
      + row("Coat", esc(g(r, "coat") || "-"))
      + row("Ear notch", esc(g(r, "ear") || "none"))
      + row("Cage card", '<span class="mono">' + esc(g(r, "cage") || "-") + "</span>")
      + row("Crate", esc(g(r, "crate") || "-") +
            (g(r, "comp") ? " / compartment " + esc(g(r, "comp")) : ""))
      + (g(r, "cmt") ? row("Comments", esc(g(r, "cmt"))) : "");

    sec.querySelector(".page-body").innerHTML =
      '<div class="wrap">' +
      '<div class="breadcrumb"><a data-go="02">Animals</a> &rsaquo; ' +
        esc(label(r)) + "</div>" +
      '<div class="page-head"><div><h1>Mouse ' + esc(label(r)) + "</h1>" +
      '<div class="sub">' + sexFull(r) + " &middot; " +
      esc(grp.label || g(r, "grp") || "no group") + "</div></div>" +
      '<div class="btn-row">' +
      (dead ? '<button class="btn primary" data-go="04">Open necropsy</button>'
            : '<button class="btn" data-go="04">Necropsy form</button>') +
      '<button class="btn" data-go="05">Histopathology</button>' +
      '<button class="btn" data-go="10">Echocardiography</button></div></div>' +
      warn +
      '<div class="split"><div><div class="panel">' +
      '<div class="panel-head"><h2>Animal</h2></div>' +
      '<div class="panel-body"><div class="dl">' + dl + "</div></div></div>" +
      '<div class="panel"><div class="panel-head"><h2>Samples</h2></div>' +
      '<div class="panel-body table-empty">No samples collected.</div></div></div>' +
      '<div><div class="panel"><div class="panel-head"><h3>Necropsy</h3></div>' +
      '<div class="panel-body table-empty small">' +
      (dead ? "No necropsy record yet." : "The animal is on study.") + "</div></div>" +
      '<div class="panel"><div class="panel-head"><h3>Observations</h3></div>' +
      '<div class="panel-body table-empty small">No observations recorded.</div></div>' +
      '<div class="panel"><div class="panel-head"><h3>Echocardiography</h3></div>' +
      '<div class="panel-body table-empty small">Not in the echo subset.</div></div>' +
      "</div></div></div>";
  }

  function applyNecropsySex(r) {
    var sec = document.getElementById("sec-04-necropsy");
    var alt = document.getElementById("necropsy-alt");
    if (!sec || !alt) return;
    var want = sexFull(r), main = sec.querySelector(".page-body");
    if (alt.dataset.sex !== want) return;
    var held = main.innerHTML;
    main.innerHTML = alt.innerHTML;
    alt.innerHTML = held;
    alt.dataset.sex = (want === "Female") ? "Male" : "Female";
  }

  function patchHeader(secId, r, titleFn, subFn) {
    var sec = document.getElementById(secId);
    if (!sec) return;
    var h1 = sec.querySelector("h1"), sub = sec.querySelector(".page-head .sub");
    var crumb = sec.querySelector(".breadcrumb");
    if (h1) h1.innerHTML = titleFn(r);
    if (sub) sub.innerHTML = subFn(r);
    if (crumb) {
      var links = crumb.querySelectorAll("a");
      var last = links[links.length - 1];
      if (last && /mouse/i.test(last.textContent)) last.textContent = "mouse " + label(r);
    }
  }

  function select(idx) {
    var r = ROWS[idx];
    if (!r) return;
    state.sel = idx;
    var grp = GROUPS[g(r, "grp")] || {}, age = ageOf(r);
    renderRecord(r);
    applyNecropsySex(r);
    patchHeader("sec-04-necropsy", r,
      function (x) { return "Necropsy &mdash; mouse " + esc(label(x)) +
        ' <span class="badge warn">in progress</span>'; },
      function (x) { return sexFull(x) + " &middot; " +
        esc(grp.label || g(x, "grp") || "no group") + " &middot; " +
        (g(x, "dd") ? "died " + dmy(g(x, "dd")) : "no date of death recorded") +
        (age != null && g(x, "dd") ? " at " + age + " days" : ""); });
    patchHeader("sec-05-histopath", r,
      function (x) { return "Case &mdash; mouse " + esc(label(x)); },
      function (x) { return sexFull(x) + " &middot; " +
        esc(grp.label || g(x, "grp") || "no group") +
        (age != null && g(x, "dd") ? " &middot; died at " + age + " days" : ""); });
    patchHeader("sec-10-echo", r,
      function (x) { return "Mouse " + esc(label(x)) + " &mdash; serial echocardiography"; },
      function (x) { return sexFull(x) + " &middot; " +
        esc(grp.label || g(x, "grp") || "no group") +
        " &middot; 0 of 5 timepoints recorded"; });

    var bar = document.getElementById("sel-bar");
    bar.classList.add("on");
    bar.querySelector(".what").innerHTML =
      "Showing <strong>mouse " + esc(label(r)) + "</strong> &middot; " + sexFull(r) +
      " &middot; " + esc(g(r, "grp") || "no group") + " &middot; " + esc(g(r, "st"));
  }

  function showTab(id) {
    document.querySelectorAll(".shell-tabs button").forEach(function (t) {
      t.setAttribute("aria-selected", String(t.dataset.target === id));
    });
    document.querySelectorAll(".page-section").forEach(function (s) {
      s.classList.toggle("active", s.id === id);
    });
    window.scrollTo(0, 0);
  }
  function goCode(code) {
    var match = Array.prototype.find.call(
      document.querySelectorAll(".page-section"),
      function (s) { return s.id.indexOf("sec-" + code) === 0; });
    if (match) showTab(match.id);
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll(".shell-tabs button").forEach(function (tab) {
      tab.addEventListener("click", function () { showTab(tab.dataset.target); });
    });

    var sec = document.getElementById("sec-02-animals");
    if (sec) {
      var form = sec.querySelector("form");
      function read() {
        state.q = (form.querySelector("[name=q]") || {}).value || "";
        state.sex = (form.querySelector("[name=sex]") || {}).value || "";
        var gsel = form.querySelector("[name=group]");
        state.group = "";
        if (gsel && gsel.selectedIndex > 0)
          state.group = gsel.options[gsel.selectedIndex].textContent.trim();
        state.status = (form.querySelector("[name=status]") || {}).value || "";
        state.satellite = (form.querySelector("[name=satellite]") || {}).value || "";
        state.page = 1;
        renderList();
      }
      if (form) {
        form.addEventListener("submit", function (e) { e.preventDefault(); read(); });
        form.querySelectorAll("input, select").forEach(function (el) {
          el.addEventListener("input", read);
          el.addEventListener("change", read);
        });
        var clear = sec.querySelector('a.btn[href="/animals"]');
        if (clear) clear.addEventListener("click", function (e) {
          e.preventDefault(); form.reset(); read();
        });
      }
      sec.querySelectorAll("thead a").forEach(function (a) {
        a.addEventListener("click", function (e) {
          e.preventDefault();
          var m = /sort=(\w+)/.exec(a.getAttribute("href") || "");
          var k = m ? m[1] : "id";
          state.dir = (state.sort === k && state.dir === "asc") ? "desc" : "asc";
          state.sort = k;
          renderList();
        });
      });
      sec.addEventListener("click", function (e) {
        var pg = e.target.closest("[data-page]");
        if (pg) { state.page = parseInt(pg.dataset.page, 10); renderList(); return; }
        var tr = e.target.closest("tr[data-pick]");
        if (tr) {
          select(parseInt(tr.dataset.pick, 10));
          goCode(e.target.closest("[data-go]") ? "04" : "03");
        }
      });
      renderList();
    }

    document.body.addEventListener("click", function (e) {
      var link = e.target.closest('a[href^="/"]');
      if (link) e.preventDefault();          /* a static demo goes nowhere */
      var go = e.target.closest("[data-go]");
      if (go) { e.preventDefault(); goCode(go.dataset.go); }
    });

    document.body.addEventListener("change", function (e) {
      var box = e.target.closest("[data-organ-toggle]");
      if (!box) return;
      var item = box.closest(".organ-item");
      if (!item) return;
      var note = item.querySelector(".organ-note");
      item.classList.toggle("flagged", box.checked);
      if (!note) return;
      if (box.checked) { note.hidden = false; note.focus(); }
      else if (!note.value.trim()) { note.hidden = true; }
    });

    var start = ROWS.findIndex(function (r) { return g(r, "id") === DEFAULT_ID; });
    if (start >= 0) select(start);
  });
})();
