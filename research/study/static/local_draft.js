(function () {
  const root = document.querySelector("[data-participant]");
  if (!root) return;
  const participant = root.dataset.participant || "";
  if (!participant) return;
  const prefix = `chi27-draft:${participant}:`;

  function storageKey(stage) {
    return prefix + stage;
  }

  function formAnswers(form) {
    const answers = {};
    for (const element of form.elements) {
      if (!element.name || element.name === "csrf_token" || element.name === "from_portal" || element.disabled) continue;
      if (element.type === "checkbox") {
        const group = form.querySelectorAll(`[name="${CSS.escape(element.name)}"]`);
        if (group.length > 1) {
          answers[element.name] = Array.from(group).filter((item) => item.checked).map((item) => item.value);
        } else {
          answers[element.name] = element.checked;
        }
      } else if (element.type === "radio") {
        if (element.checked) answers[element.name] = element.value;
      } else {
        answers[element.name] = element.value;
      }
    }
    return answers;
  }

  function applyAnswers(form, answers) {
    if (!answers || typeof answers !== "object") return;
    for (const element of form.elements) {
      if (!element.name || !(element.name in answers) || element.disabled) continue;
      const value = answers[element.name];
      if (element.type === "checkbox") {
        const group = form.querySelectorAll(`[name="${CSS.escape(element.name)}"]`);
        element.checked = group.length > 1 ? Array.isArray(value) && value.indexOf(element.value) !== -1 : Boolean(value);
      } else if (element.type === "radio") {
        element.checked = String(value) === element.value;
      } else {
        element.value = value == null ? "" : String(value);
      }
    }
  }

  function markLocal(form, saved) {
    const status = form.querySelector(".save-status") || document.querySelector(".save-status");
    if (!status || status.textContent.indexOf("已提交") !== -1) return;
    status.textContent = saved
      ? "本机已记住填写内容；点提交后才会写入研究数据"
      : "尚未提交；填写会先记在本机，点提交后才进入研究库";
  }

  for (const form of document.querySelectorAll("form[data-local-draft]")) {
    const stage = form.dataset.stage || "contact";
    const locked = Boolean(form.querySelector("fieldset[disabled], .lock-note"));
    if (locked) {
      try { localStorage.removeItem(storageKey(stage)); } catch (_error) {}
      continue;
    }
    try {
      const stored = JSON.parse(localStorage.getItem(storageKey(stage)) || "null");
      if (stored && stored.answers) {
        applyAnswers(form, stored.answers);
        markLocal(form, true);
      }
    } catch (_error) {}
    let timer = 0;
    form.addEventListener("input", function () {
      window.clearTimeout(timer);
      timer = window.setTimeout(function () {
        try {
          localStorage.setItem(storageKey(stage), JSON.stringify({ answers: formAnswers(form), at: Date.now() }));
          markLocal(form, true);
        } catch (_error) {}
      }, 200);
    });
    form.addEventListener("change", function () {
      form.dispatchEvent(new Event("input", { bubbles: true }));
    });
    form.addEventListener("submit", function () {
      try { localStorage.removeItem(storageKey(stage)); } catch (_error) {}
    });
  }
})();
