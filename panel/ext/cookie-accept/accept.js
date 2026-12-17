(() => {
  const LABELS = ["kabul ediyorum", "tümünü kabul et", "kabul et", "accept all", "i accept", "accept"];
  const norm = (t) => (t || "").replace(/\s+/g, " ").trim().toLocaleLowerCase("tr");

  function tryAccept() {
    const els = document.querySelectorAll("button, a, [role=button], input[type=button], input[type=submit]");
    for (const el of els) {
      const text = norm(el.innerText || el.value);
      if (!LABELS.includes(text)) continue;
      // Sadece cerez bildirimi icindeki butona bas
      let box = el.parentElement, ok = false;
      for (let i = 0; i < 6 && box; i++, box = box.parentElement) {
        const t = norm(box.innerText);
        if (t.includes("çerez") || t.includes("cookie")) { ok = true; break; }
      }
      if (ok && el.offsetParent !== null) {
        el.click();
        return true;
      }
    }
    return false;
  }

  if (tryAccept()) return;
  const obs = new MutationObserver(() => { if (tryAccept()) obs.disconnect(); });
  obs.observe(document.documentElement, { childList: true, subtree: true });
  setTimeout(() => obs.disconnect(), 120000);
})();
