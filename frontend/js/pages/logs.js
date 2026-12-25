import { api, emptyState, fail, h } from "../lib.js";

export default async function logs(page) {
  const sources = await api("GET", "/api/logs");
  if (!sources.length) {
    page.show(page.heading(), h("section.block", emptyState("Belum ada log", "Log muncul setelah web server terpasang.", h("a.button.primary", { href: "#/dasbor" }, "Buka Dasbor"))));
    return;
  }
  const source = h("select", { "aria-label": "Sumber log" }, sources.map((s) => h("option", { value: s.key }, s.label)));
  const lines = h("select", { "aria-label": "Jumlah baris" }, [100, 300, 1000].map((n) => h("option", { value: n }, `${n} baris`)));
  const filter = h("input", { type: "search", placeholder: "Saring baris", "aria-label": "Saring baris" });
  const live = h("input", { type: "checkbox" });
  const path = h("span.muted.small.mono");
  const out = h("pre.console.log", { tabindex: "0", "aria-label": "Isi log" });
  let text = "";
  const draw = () => {
    const q = filter.value.toLowerCase();
    const shown = q ? text.split("\n").filter((l) => l.toLowerCase().includes(q)).join("\n") : text;
    out.textContent = shown || (q ? "Tidak ada baris yang cocok." : "Log ini masih kosong.");
    out.scrollTop = out.scrollHeight;
  };
  const load = async () => {
    const key = source.value;
    const data = await api("GET", "/api/log", undefined, { key, lines: lines.value });
    if (key !== source.value) return;
    path.textContent = data.path;
    if (data.text !== text || !out.textContent) { text = data.text; draw(); }
  };
  const change = () => { text = ""; out.textContent = ""; load().catch(fail); };
  source.addEventListener("change", change);
  lines.addEventListener("change", change);
  filter.addEventListener("input", draw);
  await load();
  page.show(page.heading(h("label.check", live, "Perbarui otomatis")),
    h("section.block", h("header", h("div.cols.grow", source, lines, filter)), out), path);
  draw();
  const timer = setInterval(() => live.checked && !document.hidden && load().catch(() => {}), 2500);
  page.onLeave(() => clearInterval(timer));
}
