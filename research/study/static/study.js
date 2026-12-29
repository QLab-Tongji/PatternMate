(function () {
  const forms = Array.from(document.querySelectorAll("form[data-autosave-url]"));
  const timers = new WeakMap();

  function formAnswers(target) {
    const data = new FormData(target);
    const answers = {};
    for (const element of target.elements) {
      if (!element.name || element.name === "csrf_token" || element.disabled) continue;
      if (element.type === "checkbox") {
        if (target.querySelectorAll(`[name="${CSS.escape(element.name)}"]`).length > 1) {
          answers[element.name] = data.getAll(element.name);
        } else {
          answers[element.name] = data.has(element.name);
        }
      } else if (element.type !== "radio" || element.checked) {
        answers[element.name] = data.get(element.name) || "";
      }
    }
    return answers;
  }

  async function saveDraft(form) {
    const status = form.querySelector("[data-save-status]") || document.getElementById("save-status");
    if (!status) return;
    status.textContent = "正在保存…";
    try {
      const response = await fetch(form.dataset.autosaveUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ csrf_token: form.elements.csrf_token.value, answers: formAnswers(form) })
      });
      if (!response.ok) throw new Error("save failed");
      status.textContent = "草稿已保存";
    } catch (_error) {
      status.textContent = "暂时无法自动保存，请勿关闭页面并尝试正式提交。";
    }
  }

  for (const form of forms) {
    form.addEventListener("input", function () {
      const status = form.querySelector("[data-save-status]") || document.getElementById("save-status");
      if (!status) return;
      status.textContent = "有尚未保存的修改";
      clearTimeout(timers.get(form));
      timers.set(form, setTimeout(() => saveDraft(form), 700));
    });
  }

  for (const action of ["start", "finish"]) {
    const button = document.getElementById(`task-${action}`);
    if (!button) continue;
    button.addEventListener("click", async function () {
      button.disabled = true;
      const response = await fetch(`/api/design-task/${action}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ csrf_token: window.CSRF_TOKEN })
      });
      document.getElementById("task-status").textContent = response.ok ? (action === "start" ? "设计计时已开始。" : "设计任务已标记完成。") : "记录失败，请联系研究人员。";
      button.disabled = false;
    });
  }
})();
