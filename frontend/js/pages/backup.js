import { api, button, confirm, date, dialog, emptyState, field, follow, h, select, size, toast } from "../lib.js";

export default async function backup(page) {
  const [data, overview] = await Promise.all([api("GET", "/api/backups"), api("GET", "/api/overview")]);
  const add = async () => {
    // Backup file tetap bisa dibuat walaupun server database sedang mati.
    const dbs = await api("GET", "/api/databases").then((d) => d.databases.map((x) => x.name), () => null);
    let job;
    await dialog({
      title: "Buat backup", confirm: "Mulai backup",
      body: [field("Website", select("domain", overview.sites.map((s) => [s.domain, s.domain]))),
        dbs === null ? h("p.notice", "Server database tidak berjalan, jadi hanya file yang dibackup.")
          : dbs.length > 0 && h("fieldset.form", h("legend", "Sertakan database"), dbs.map((d) => h("label.check", h("input", { type: "checkbox", name: "databases", value: d, "data-list": "1" }), h("span.mono", d))))],
      submit: async (v) => { job = await api("POST", "/api/backups", { domain: v.domain, databases: v.databases || [] }); },
    });
    if (job) {
      await follow(job);
      page.reload();
    }
  };
  const row = (b) => h("tr",
    h("td.name", b.site), h("td", date(b.time)), h("td.num", size(b.size)),
    h("td.end",
      button("Pulihkan", async () => {
        let job;
        await confirm(`Pulihkan ${b.site}?`, `File dan database akan ditimpa dengan isi backup ${date(b.time)}. File baru yang tidak ada di backup dibiarkan.`, "Pulihkan backup",
          async () => { job = await api("POST", "/api/backups/restore", { name: b.name }); });
        if (job) await follow(job);
      }, "compact"),
      h("a.button.compact", { href: "/api/backups/download?name=" + encodeURIComponent(b.name), download: "" }, "Unduh"),
      button("Hapus", async () => (await confirm("Hapus backup ini?", b.name, "Hapus backup", async () => {
        await api("DELETE", "/api/backups", undefined, { name: b.name });
        toast("Backup dihapus.");
      })) && page.reload(), "compact danger")));
  const ready = overview.sites.length > 0;
  page.show(page.heading(ready && data.items.length > 0 && button("Buat backup", add, "primary")),
    h("section.block", data.items.length
      ? h("div.scroll", h("table", h("thead", h("tr", h("th", "Website"), h("th", "Dibuat"), h("th.num", "Ukuran"), h("th", ""))), h("tbody", data.items.map(row))))
      : emptyState("Belum ada backup", ready ? "Satu backup berisi folder website dan database yang Anda pilih." : "Tambahkan website dulu, lalu buat backupnya di sini.",
        ready ? button("Buat backup", add, "primary") : h("a.button.primary", { href: "#/website?baru" }, "Tambah website"))),
    h("p.muted.small", "Disimpan di ", h("code", data.folder), ". Salin ke disk lain agar tetap aman jika disk ini rusak."));
}
