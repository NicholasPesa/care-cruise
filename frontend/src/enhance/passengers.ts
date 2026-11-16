/* Progressive enhancement for the booking form. The Django formset (prefix "p") stays
   server-rendered; this only clones the empty form for extra passengers and keeps the
   stateroom summary next to the choices it describes. */
export function enhancePassengerFormset() {
  const add = document.getElementById("add-passenger") as HTMLButtonElement | null;
  const total = document.getElementById("id_p-TOTAL_FORMS") as HTMLInputElement | null;
  const max = document.getElementById("id_p-MAX_NUM_FORMS") as HTMLInputElement | null;
  const list = document.getElementById("passengers");
  const template = document.getElementById("passenger-template") as HTMLTemplateElement | null;
  if (add && total && max && list && template) {
    const limit = parseInt(max.value, 10);
    const sync = () => {
      const n = parseInt(total.value, 10);
      add.disabled = n >= limit;
      add.setAttribute("aria-disabled", String(n >= limit));
    };
    add.addEventListener("click", () => {
      const n = parseInt(total.value, 10);
      if (n >= limit) return;
      const html = template.innerHTML.replace(/__prefix__/g, String(n)).replace(/__N__/g, String(n + 1));
      list.insertAdjacentHTML("beforeend", html);
      total.value = String(n + 1);
      sync();
      const first = list.lastElementChild?.querySelector<HTMLElement>("input, select");
      first?.focus();
    });
    sync();
  }

  const summary = document.getElementById("room-summary");
  const boxes = Array.from(document.querySelectorAll<HTMLInputElement>('input[name="rooms"]'));
  if (summary && boxes.length) {
    const update = () => {
      const chosen = boxes.filter((b) => b.checked && !b.disabled);
      if (!chosen.length) {
        summary.textContent = "No stateroom selected yet. Every passenger must be assigned to one of the selected rooms.";
        return;
      }
      const beds = chosen.reduce((sum, b) => sum + parseInt(b.dataset.beds ?? "0", 10), 0);
      const rooms = chosen.map((b) => b.value).join(", ");
      summary.textContent = `${chosen.length} stateroom${chosen.length === 1 ? "" : "s"} selected (${rooms}): ${beds} bed${beds === 1 ? "" : "s"} for guests who use a bed.`;
    };
    boxes.forEach((b) => b.addEventListener("change", update));
    update();
  }
}
