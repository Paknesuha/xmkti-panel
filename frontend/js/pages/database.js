import { api, button, confirm, dialog, emptyState, field, h, randomPassword, size, toast, upload } from "../lib.js";
import { credentials } from "./sites.js";

export default async function database(page) {
  const data = await api("GET", "/api/databases");
  const add = () => create(data).then((ok) => ok && page.reload());
  const dbs = h("section.block", data.databases.length
    ? h("div.scroll", h("table",
      h("thead", h("tr", h("th", "Database"), h("th", "User"), h("th.num", "Tabel"), h("th.num", "Ukuran"), h("th", ""))),
      h("tbody", data.databases.map((d) => h("tr",
        h("td.name.mono", d.name),
        h("td", h("span.row", d.users.length ? d.users.map((u) => h("span.tag", u)) : h("span.muted", "Belum ada"))),
        h("td.num", String(d.tables)), h("td.num", size(d.size)),
        h("td.end",
          h("a.button.compact", { href: "/api/databases/export?name=" + encodeURIComponent(d.name), download: "" }, "Ekspor"),
          button("Impor", async () => (await importer(d.name)) && page.reload(), "compact"),
          button("Hapus", async () => (await drop(d)) && page.reload(), "compact danger")))))))
    : emptyState("Belum ada database", "Buat database beserta usernya sekaligus. User hanya mendapat akses ke database itu.", button("Buat database", add, "primary")));
  const users = data.users.length > 0 && h("section.block", h("header", h("h2", "User database")),
    h("div.scroll", h("table", h("tbody", data.users.map((u) => h("tr",
      h("td.name.mono", u),
      h("td.end",
        button("Ganti password", () => password(u), "compact"),
        button("Hapus", async () => (await confirm(`Hapus user ${u}?`, "Aplikasi yang memakai user ini tidak bisa lagi masuk ke database.", "Hapus user", async () => {
          await api("DELETE", "/api/databases/user", undefined, { user: u });
          toast(`User ${u} dihapus.`);
        })) && page.reload(), "compact danger"))))))));
  page.show(page.heading(h("span.muted.small", data.version), data.databases.length > 0 && button("Buat database", add, "primary")), dbs, users);
}

function create() {
  const pass = h("input.mono", { name: "password", value: randomPassword(), autocomplete: "off" });
  const name = h("input.mono", { name: "name", required: true, placeholder: "db_siakad", pattern: "[A-Za-z0-9_]{1,64}", title: "Huruf, angka, dan garis bawah" });
  return dialog({
    title: "Buat database", confirm: "Buat database",
    body: [field("Nama database", name),
      field("User", h("input.mono", { name: "user", placeholder: "siakad", pattern: "[A-Za-z0-9_]{1,32}", title: "Huruf, angka, dan garis bawah" }), "Boleh dikosongkan. Untuk memakai user yang sudah ada, kosongkan passwordnya."),
      field("Password", h("div.joined", pass, h("button", { type: "button", onclick: () => { pass.value = randomPassword(); } }, "Acak")))],
    submit: async (v) => {
      await api("POST", "/api/databases", { ...v, password: v.user ? v.password : "" });
      toast(`Database ${v.name} dibuat.`);
      if (v.user && v.password) setTimeout(() => credentials(v.name, v.user, v.password), 0);
    },
  });
}

function password(user) {
  const pass = h("input.mono", { name: "password", required: true, value: randomPassword(), autocomplete: "off" });
  return dialog({
    title: `Ganti password ${user}`, confirm: "Ganti password",
    body: [field("Password baru", h("div.joined", pass, h("button", { type: "button", onclick: () => { pass.value = randomPassword(); } }, "Acak")), "Salin dulu, lalu perbarui konfigurasi aplikasi yang memakainya.")],
    submit: async (v) => {
      await api("POST", "/api/databases/user", { user, password: v.password });
      toast(`Password ${user} diganti.`);
    },
  });
}

function importer(name) {
  const bar = h("progress", { max: 1, value: 0, hidden: true });
  return dialog({
    title: `Impor ke ${name}`, confirm: "Impor",
    body: [field("File .sql atau .sql.gz", h("input", { type: "file", name: "file", required: true, accept: ".sql,.gz" }), "Tabel bernama sama bisa tertimpa, tergantung isi file."), bar],
    submit: async (_v, form) => {
      bar.hidden = false;
      try {
        await upload("/api/databases/import", { name }, form.elements.file.files[0], (p) => { bar.value = p; });
      } finally {
        bar.hidden = true;
      }
      toast(`Impor ke ${name} selesai.`);
    },
  });
}

function drop(d) {
  return dialog({
    title: `Hapus database ${d.name}?`, confirm: "Hapus database", danger: true,
    body: [h("p", `${d.tables} tabel akan hilang permanen dan tidak masuk tempat sampah. Ekspor dulu bila datanya masih diperlukan.`),
      field(`Ketik ${d.name} untuk melanjutkan`, h("input.mono", { name: "typed", required: true, autocomplete: "off" }))],
    submit: async (v) => {
      if (v.typed !== d.name) throw new Error("Nama yang diketik tidak sama.");
      await api("DELETE", "/api/databases", undefined, { name: d.name });
      toast(`Database ${d.name} dihapus.`);
    },
  });
}
