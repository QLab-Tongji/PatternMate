(function () {
  const rail = document.querySelector(".review-progress");
  const percentage = document.getElementById("review-progress-percent");
  const sections = Array.from(document.querySelectorAll(".review-section"));
  const links = Array.from(document.querySelectorAll("[data-progress-target]"));
  if (!rail || !percentage || !sections.length) return;

  let scheduled = false;
  function updateProgress() {
    const scrollRange = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
    const progress = Math.min(100, Math.max(0, (window.scrollY / scrollRange) * 100));
    const marker = window.scrollY + Math.min(window.innerHeight * 0.32, 260);
    let activeId = sections[0].id;
    for (const section of sections) {
      if (section.offsetTop <= marker) activeId = section.id;
    }
    rail.style.setProperty("--review-progress", `${progress.toFixed(1)}%`);
    percentage.textContent = `${Math.round(progress)}%`;
    for (const link of links) {
      if (link.dataset.progressTarget === activeId) link.setAttribute("aria-current", "step");
      else link.removeAttribute("aria-current");
    }
    scheduled = false;
  }

  function scheduleUpdate() {
    if (scheduled) return;
    scheduled = true;
    window.requestAnimationFrame(updateProgress);
  }

  window.addEventListener("scroll", scheduleUpdate, { passive: true });
  window.addEventListener("resize", scheduleUpdate);
  updateProgress();
})();
