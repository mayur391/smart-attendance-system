/* Smart Attendance - shared page behaviour (no framework needed) */
document.addEventListener("DOMContentLoaded", function () {
  // ----- mobile sidebar -----
  var sidebar = document.getElementById("sidebar");
  var backdrop = document.getElementById("sidebarBackdrop");
  var toggle = document.getElementById("sidebarToggle");
  function setSidebar(open) {
    if (!sidebar) return;
    sidebar.classList.toggle("open", open);
    if (backdrop) backdrop.classList.toggle("show", open);
  }
  if (toggle) toggle.addEventListener("click", function () { setSidebar(!sidebar.classList.contains("open")); });
  if (backdrop) backdrop.addEventListener("click", function () { setSidebar(false); });

  // ----- "Are you sure?" on forms/buttons that have data-confirm="message" -----
  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (!window.confirm(form.getAttribute("data-confirm"))) event.preventDefault();
    });
  });

  // ----- Bootstrap form validation (forms with class "needs-validation") -----
  document.querySelectorAll("form.needs-validation").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (!form.checkValidity()) {
        event.preventDefault();
        event.stopPropagation();
      }
      form.classList.add("was-validated");
    });
  });

  // ----- flash messages fade away after a few seconds (not errors) -----
  document.querySelectorAll(".alert.auto-dismiss").forEach(function (alertBox) {
    setTimeout(function () {
      if (window.bootstrap) bootstrap.Alert.getOrCreateInstance(alertBox).close();
    }, 7000);
  });

  // ----- auto-submit filter forms when a <select data-autosubmit> changes -----
  document.querySelectorAll("select[data-autosubmit]").forEach(function (select) {
    select.addEventListener("change", function () { select.form.submit(); });
  });

  // ================= mark attendance page =================
  var attendanceForm = document.getElementById("attendanceForm");
  if (attendanceForm) {
    var rows = attendanceForm.querySelectorAll(".mark-row");
    var presentEl = document.getElementById("presentCount");
    var absentEl = document.getElementById("absentCount");

    function refreshCounts() {
      var present = 0, absent = 0;
      rows.forEach(function (row) {
        var checked = row.querySelector("input[type=radio]:checked");
        var isAbsent = checked && checked.value === "Absent";
        row.classList.toggle("is-absent", !!isAbsent);
        if (checked) { if (isAbsent) absent++; else present++; }
      });
      presentEl.textContent = present;
      absentEl.textContent = absent;
    }

    function markAll(value) {
      attendanceForm.querySelectorAll("input[type=radio][value=" + value + "]").forEach(function (r) { r.checked = true; });
      refreshCounts();
    }
    attendanceForm.addEventListener("change", refreshCounts);
    document.getElementById("markAllPresent").addEventListener("click", function () { markAll("Present"); });
    document.getElementById("markAllAbsent").addEventListener("click", function () { markAll("Absent"); });
    refreshCounts();
  }

  // ================= class -> subject dropdown on mark attendance page =================
  var classSelect = document.getElementById("classSelect");
  var subjectSelect = document.getElementById("subjectSelect");
  if (classSelect && subjectSelect && window.SUBJECTS) {
    var wanted = subjectSelect.getAttribute("data-selected");
    function fillSubjects() {
      var classId = classSelect.value;
      subjectSelect.innerHTML = "";
      var first = document.createElement("option");
      first.value = "";
      first.textContent = classId ? "Select subject" : "Select a class first";
      subjectSelect.appendChild(first);
      window.SUBJECTS.filter(function (s) { return String(s.class_id) === classId; }).forEach(function (s) {
        var opt = document.createElement("option");
        opt.value = s.id;
        opt.textContent = s.code + " - " + s.name;
        if (String(s.id) === wanted) opt.selected = true;
        subjectSelect.appendChild(opt);
      });
    }
    classSelect.addEventListener("change", function () { wanted = ""; fillSubjects(); });
    fillSubjects();
  }
});
