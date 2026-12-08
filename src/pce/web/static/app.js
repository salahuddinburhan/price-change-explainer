"use strict";
(function () {
  const csrf = document.querySelector('meta[name="csrf"]').content;
  const post = (url, form) => fetch(url, { method: "POST", body: form, headers: { "X-CSRF-Token": csrf } })
    .then(r => r.json().then(j => ({ status: r.status, ...j })));

  // ---- product page: load the explanation after the table is shown
  const answer = document.getElementById("answer");
  function loadAnswer(url) {
    answer.setAttribute("aria-busy", "true");
    answer.querySelectorAll(".summary,.theme,.box").forEach(n => n.classList.add("stale"));
    fetch(url).then(r => r.text()).then(html => { answer.innerHTML = html; })
      .catch(() => { answer.innerHTML = "<h2>Why it changed</h2><p class='error'>Could not load the explanation. Reload the page.</p>"; })
      .finally(() => answer.removeAttribute("aria-busy"));
  }
  if (answer) {
    loadAnswer(answer.dataset.src);
    answer.addEventListener("click", e => {
      const a = e.target.closest("a.regen");
      if (a) { e.preventDefault(); loadAnswer(a.getAttribute("href")); }
    });
  }

  // ---- product picker
  document.querySelectorAll("form.pick").forEach(f => f.addEventListener("submit", e => {
    e.preventDefault();
    const pid = f.querySelector("select").value;
    if (pid) window.location = "/product/" + encodeURIComponent(pid);
  }));

  // ---- setup / settings
  const setup = document.getElementById("setup");
  if (!setup) return;
  const $ = id => document.getElementById(id);
  let keyOk = false, foldersOk = false;
  const msg = (el, text, ok) => { el.textContent = text; el.className = "msg " + (ok ? "ok" : "bad"); };

  function refresh() {
    const keyTyped = $("api_key").value.trim() !== "";
    const keyFine = keyTyped ? keyOk : ($("has_saved_key").value === "1" || $("skip_ai").checked);
    $("save").disabled = !(keyFine && foldersOk);
  }
  $("api_key").addEventListener("input", () => { keyOk = false; $("key_tested").value = ""; refresh(); });
  $("skip_ai").addEventListener("change", refresh);
  $("test-key").addEventListener("click", () => {
    const fd = new FormData(); fd.append("api_key", $("api_key").value); fd.append("model", $("model").value);
    msg($("key-msg"), "Testing…", true);
    post("/setup/test-key", fd).then(j => {
      keyOk = !!j.ok; $("key_tested").value = keyOk ? "1" : "";
      msg($("key-msg"), j.message || "No answer.", keyOk); refresh();
    }).catch(() => msg($("key-msg"), "Could not test the key.", false));
  });
  $("model").addEventListener("change", () => { if ($("api_key").value.trim()) { keyOk = false; $("key_tested").value = ""; msg($("key-msg"), "Model changed: test the key again.", false); refresh(); } });

  function checkFolders() {
    const fd = new FormData();
    fd.append("export_dir", $("export_dir").value); fd.append("company_dir", $("company_dir").value);
    if ($("use_sample").checked) fd.append("use_sample", "1");
    $("folders").hidden = $("use_sample").checked;
    post("/setup/check-folders", fd).then(j => {
      foldersOk = j.export_ok && j.company_ok;
      msg($("folder-msg"), "SAP exports: " + j.export_msg + "  Company files: " + j.company_msg, foldersOk); refresh();
    });
  }
  $("check-folders").addEventListener("click", checkFolders);
  $("use_sample").addEventListener("change", checkFolders);
  ["export_dir", "company_dir"].forEach(id => $(id).addEventListener("change", checkFolders));
  document.querySelectorAll("button.browse").forEach(b => b.addEventListener("click", () => {
    b.disabled = true;
    post("/setup/browse", new FormData()).then(j => { if (j.path) { $(b.dataset.for).value = j.path; checkFolders(); } })
      .finally(() => { b.disabled = false; });
  }));
  if ($("use_sample").checked || ($("export_dir").value && $("company_dir").value)) checkFolders();

  setup.addEventListener("submit", e => {
    e.preventDefault();
    const fd = new FormData(setup);
    if (!$("use_sample").checked) fd.delete("use_sample");
    if (!$("skip_ai").checked) fd.delete("skip_ai");
    $("save").disabled = true;
    post("/setup/save", fd).then(j => {
      if (j.ok) { window.location = j.redirect || "/"; } else { msg($("save-msg"), j.message || "Could not save.", false); refresh(); }
    });
  });
})();
