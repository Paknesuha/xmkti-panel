import { api, busy, emptyState, field, h, select, toast, toggle, values } from "../lib.js";

const ZONES = ["Asia/Jakarta", "Asia/Makassar", "Asia/Jayapura", "UTC"];

export default async function php(page) {
  const { php: versions } = await api("GET", "/api/overview");
  if (!versions.length) {
    page.show(page.heading(), h("section.block", emptyState("PHP belum terpasang", "Setelah terpasang, batas unggahan, memori, dan ekstensi bisa diatur di sini.", h("a.button.primary", { href: "#/dasbor" }, "Buka Dasbor"))));
    return;
  }
  const wanted = page.params.get("v");
  const version = versions.includes(wanted) ? wanted : versions.at(-1);
  const info = await api("GET", "/api/php", undefined, { version });
  const s = info.settings;
  const text = (key, label, hint) => field(label, h("input.mono", { name: key, value: s[key], placeholder: "Bawaan PHP" }), hint);
  const zones = [...new Set([s["date.timezone"], ...ZONES])].map((z) => [z, z || "Belum diatur"]);
  const form = h("form.form", {
    onsubmit: (event) => {
      event.preventDefault();
    },
  },
  h("div.cols",
    text("upload_max_filesize", "Ukuran unggahan maksimum", "Contoh: 64M"),
    text("post_max_size", "Ukuran kiriman maksimum", "Samakan atau lebih besar dari unggahan"),
    text("memory_limit", "Batas memori", "Contoh: 256M"),
    text("max_execution_time", "Waktu eksekusi maksimum", "Dalam detik"),
    text("max_input_vars", "Jumlah isian maksimum", "Naikkan untuk formulir nilai yang panjang"),
    field("Zona waktu", select("date.timezone", zones, s["date.timezone"])),
    field("Tampilkan error", select("display_errors", [["On", "Ya, untuk pengembangan"], ["Off", "Tidak"]], s.display_errors))),
  h("div.row", h("button.primary", {
    type: "submit", onclick: busy(async (event) => {
      event.preventDefault();
      const all = values(form);
      // Kosong berarti memakai bawaan PHP, jadi tidak dikirim.
      const settings = Object.fromEntries(Object.entries(all).filter(([, v]) => v !== ""));
      await api("POST", "/api/php", { version, settings });
      toast("Pengaturan PHP disimpan dan sudah berlaku.");
      page.reload();
    }),
  }, "Simpan pengaturan"), h("span.muted.small.mono", info.file)));

  const list = h("div.exts", info.extensions.map((e) => h("label", { "data-name": e.name.toLowerCase() }, e.name, toggle(e.enabled, `Ekstensi ${e.name}`, async (on) => {
    await api("POST", "/api/php/extension", { version, name: e.name, enabled: on });
    toast(`Ekstensi ${e.name} ${on ? "diaktifkan" : "dimatikan"}.`);
  }))));
  const search = h("input", { type: "search", placeholder: "Cari ekstensi", "aria-label": "Cari ekstensi", oninput: () => {
    for (const el of list.children) el.hidden = !el.dataset.name.includes(search.value.toLowerCase().trim());
  } });

  page.show(page.heading(versions.length > 1 && h("div.tabs", versions.map((v) => h("button", { type: "button", "aria-pressed": String(v === version), onclick: () => { location.hash = "#/php?v=" + v; } }, "PHP " + v)))),
    h("section.block", h("header", h("h2", `Pengaturan PHP ${version}`)), h("div.pad", form)),
    h("section.block", h("header", h("h2", "Ekstensi"), h("div", search)), h("div.pad", list)));
}
