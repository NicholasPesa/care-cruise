import "@fontsource-variable/source-sans-3/index.css";
import "@fontsource-variable/source-serif-4/standard.css";
import "./app.css";

import { createRoot } from "react-dom/client";
import type { ComponentType } from "react";
import { MobileNav } from "@/islands/MobileNav";
import { ConfirmSubmit } from "@/islands/ConfirmSubmit";
import { enhancePassengerFormset } from "@/enhance/passengers";
import { enhanceAnalytics } from "@/enhance/analytics";

/* Islands: a Django template renders <div data-island="name" data-props-id="id-of-json_script">.
   Everything else on the page stays server-rendered. */
const islands: Record<string, ComponentType<any>> = {
  "mobile-nav": MobileNav,
  "confirm-submit": ConfirmSubmit,
};

function readProps(el: HTMLElement): Record<string, unknown> {
  const id = el.dataset.propsId;
  const script = id ? document.getElementById(id) : null;
  if (!script?.textContent) return {};
  try {
    return JSON.parse(script.textContent) as Record<string, unknown>;
  } catch {
    return {};
  }
}

document.querySelectorAll<HTMLElement>("[data-island]").forEach((el) => {
  const Island = islands[el.dataset.island ?? ""];
  if (!Island) return;
  const props = readProps(el);
  el.replaceChildren();
  createRoot(el).render(<Island {...props} />);
});

enhancePassengerFormset();
enhanceAnalytics();
