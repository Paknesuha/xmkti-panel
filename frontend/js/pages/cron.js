import { api, button, confirm, dialog, emptyState, field, h, select, toast, toggle } from "../lib.js";

const PRESETS = [["0 2 * * *", "Setiap hari pukul 02.00"], ["0 * * * *", "Setiap jam"], ["*/5 * * * *", "Setiap 5 menit"], ["* * * * *", "Setiap menit"], ["0 3 * * 0", "Setiap Minggu pukul 03.00"], ["0 1 1 * *", "Setiap tanggal 1 pukul 01.00"], ["", "Atur sendiri"]];
const describe = (s) => PRESETS.find(([v]) => v === s)?.[1];

export default async function cron(page) {
  const [data, overview] = await Promise.all([api("GET", "/api/cron"), api("GET", "/api/overview")]);
  const add = () => editor(data, overview.sites).then((ok) => ok && page.reload());
  page.show(page.heading(data.items.length > 0 && button("Tambah tugas", add, "primary")),
    h("section.block", data.items.length
      ? h("div.scroll", h("table", h("thead", h("tr", ["Tugas", "Jadwal", "Aktif", ""].map((t) => h("th", t)))),
        h("tbody", data.items.map((i) => h("tr", { class: i.enabled ? "" : "off" },
          h("td", h("div.name", i.name), h("code.muted", i.command)),
          h("td", h("code", i.schedule), describe(i.schedule) && h("div.muted.small", describe(i.schedule))),
          h("td", toggle(i.enabled, `Aktifkan ${i.name}`, async (on) => { await api("PATCH", "/api/cron", { enabled: on }, { id: i.id }); page.reload(); })),
          h("td.end", button("Hapus", async () => (await confirm(`Hapus tugas ${i.name}?`, i.command, "Hapus tugas", () => api("DELETE", "/api/cron", undefined, { id: i.id }))) && page.reload(), "compact danger")))))))
      : emptyState("Belum ada tugas terjadwal", "Jalankan backup otomatis atau scheduler Laravel pada waktu tertentu.", button("Tambah tugas", add, "primary"))),
    h("p.muted.small", "Tugas berjalan sebagai user Anda lewat cron, walaupun panel dimatikan."));
}

function editor(data, sites) {
  const command = h("input.mono", { name: "command", required: true, spellcheck: "false" });
  const name = h("input", { name: "name", required: true, maxlength: 80 });
  const schedule = h("input.mono", { name: "schedule", required: true, value: PRESETS[0][0] });
  const preset = h("select", { onchange: () => { if (preset.value) schedule.value = preset.value; schedule.focus(); } }, PRESETS.map(([v, t]) => h("option", { value: v }, t)));
  const kinds = [["", "Perintah sendiri"], ...sites.map((s) => [s.domain, `Backup ${s.domain}`])];
  const kind = select("", kinds, "");
  kind.addEventListener("change", () => {
    if (!kind.value) return;
    name.value = `Backup ${kind.value}`;
    command.value = `${data.backup_command} ${kind.value}`;
  });
  return dialog({
    title: "Tambah tugas terjadwal", confirm: "Tambah tugas",
    body: [sites.length > 0 && field("Isi cepat", kind, "Untuk menyertakan database, tambahkan --db nama_database di akhir perintah."),
      field("Nama", name), field("Perintah", command),
      h("div.cols", field("Waktu", preset), field("Jadwal cron", schedule, "Menit, jam, tanggal, bulan, hari"))],
    submit: async (v) => { await api("POST", "/api/cron", { name: v.name, schedule: v.schedule, command: v.command }); toast("Tugas ditambahkan."); },
  });
}
