import { api, button, busy, dialog, field, h, session, toast, values } from "../lib.js";

export default async function settings(page) {
  const s = await api("GET", "/api/settings");
  const windows = session.platform === "windows";

  const card = (title, form, send) => {
    form.addEventListener("submit", (e) => e.preventDefault());
    form.append(h("div.row", h("button.primary", { type: "submit", onclick: busy(async (e) => {
      if (!form.reportValidity()) return;
      e.preventDefault();
      await send(values(form));
    }) }, title[1])));
    return h("section.block.narrow", h("header", h("h2", title[0])), h("div.pad", form));
  };

  const general = card(["Umum", "Simpan"], h("form.form",
    field("Folder website bawaan", h("input.mono", { name: "web_root", value: s.web_root, required: true }), "Dipakai sebagai saran saat menambah website."),
    windows && field("Lokasi XAMPP", h("input.mono", { name: "xampp", value: s.xampp, placeholder: "C:\\xampp" }), "Kosongkan agar dicari otomatis."),
    field("Backup yang disimpan per website", h("input", { name: "backup_keep", type: "number", min: 1, max: 100, value: s.backup_keep }), "Backup terlama dihapus otomatis bila melebihi jumlah ini.")),
  async (v) => { await api("POST", "/api/settings", v); toast("Pengaturan disimpan."); });

  const password = h("form.form",
    field("Password sekarang", h("input", { type: "password", name: "old", required: true, autocomplete: "current-password" })),
    h("div.cols", field("Password baru", h("input", { type: "password", name: "new", required: true, minlength: 8, autocomplete: "new-password" }), "Minimal 8 karakter."),
      field("Ulangi password baru", h("input", { type: "password", name: "again", required: true, autocomplete: "new-password" }))));
  const account = card(["Password panel", "Ganti password"], password, async (v) => {
    if (v.new !== v.again) throw new Error("Kedua password baru tidak sama.");
    await api("POST", "/api/password", { old: v.old, new: v.new });
    password.reset();
    toast("Password panel diganti.");
  });

  const dbForm = () => dialog({
    title: "Akun admin database", confirm: "Uji dan simpan",
    body: [h("p", "Isi akun yang boleh membuat database dan user, biasanya root."),
      h("div.cols", field("User", h("input.mono", { name: "user", required: true, value: s.db?.user || "root" })),
        field("Password", h("input", { name: "password", type: "password", autocomplete: "off" }))),
      h("div.cols", field("Host", h("input.mono", { name: "host", value: s.db?.host || "localhost" })),
        field("Port", h("input.mono", { name: "port", type: "number", min: 1, max: 65535, value: s.db?.port || "" }), "Kosongkan untuk bawaan."))],
    submit: async (v) => { await api("POST", "/api/settings/db", v); toast("Akun admin database disimpan."); },
  }).then((ok) => ok && page.reload());
  const db = h("section.block.narrow", h("header", h("h2", "Akun admin database")), h("div.pad.form",
    h("p.muted", s.db ? h("span", "Panel masuk ke database sebagai ", h("code", s.db.user), ".") : windows ? "Bawaan XAMPP: root tanpa password." : "Panel membuat akunnya sendiri saat menu Database pertama kali dibuka."),
    h("div.row", button("Isi akun sendiri", dbForm),
      button(windows ? "Pakai bawaan XAMPP" : "Buat ulang akun panel", async () => {
        await api("POST", "/api/settings/db", { reset: true });
        toast("Akun admin database siap dipakai.");
        page.reload();
      }))));

  const steps = windows
    ? ["Unduh sertifikat CA di bawah, lalu klik dua kali.", "Pilih Install Certificate, Current User, lalu Trusted Root Certification Authorities.", "Tutup dan buka lagi browser."]
    : ["Unduh sertifikat CA di bawah.", "Chrome: buka chrome://settings/certificates, pilih Authorities, lalu Import.", "Firefox: buka Settings, cari Certificates, lalu View Certificates, Authorities, Import.", "Centang pilihan untuk mempercayai website, lalu buka ulang browser."];
  const ssl = h("section.block.narrow", h("header", h("h2", "Sertifikat SSL lokal")), h("div.pad.form",
    s.ca
      ? [h("p.muted", "Cukup dilakukan sekali. Setelah itu semua website lokal dengan SSL tampil tanpa peringatan."), h("ol.muted", steps.map((t) => h("li", t))),
        h("p.muted", "Jangan memasang sertifikat ini di komputer orang lain."), h("div.row", h("a.button", { href: "/api/ssl/ca", download: "" }, "Unduh sertifikat CA"))]
      : h("p.muted", "Aktifkan SSL pada salah satu website dulu. Sertifikat CA akan muncul di sini.")));

  page.show(page.heading(), general, account, db, ssl, h("p.muted.small", "Data panel tersimpan di ", h("code", s.data)));
}
