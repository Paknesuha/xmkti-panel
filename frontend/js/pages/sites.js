import { api, button, copy, dialog, emptyState, external, field, h, randomPassword, select, session, siteUrl, toast, toggle } from "../lib.js";

const TYPES = { php: "PHP", static: "Statis (HTML)", proxy: "Proxy ke aplikasi" };
const windows = () => session.platform === "windows";
const join = (base, name) => (windows() ? `${base.replace(/[\\/]+$/, "")}\\${name}` : `${base.replace(/\/+$/, "")}/${name}`);

function report(done, result) {
  const lines = [done, ...result.warnings];
  if (!result.running) lines.push("Web server belum berjalan. Nyalakan dari Dasbor agar website bisa dibuka.");
  toast(lines.join("\n"), lines.length > 1);
}

export default async function sites(page) {
  const data = await api("GET", "/api/overview");
  const add = () => editor(data, null).then((ok) => ok && page.reload());
  const table = h("section.block", data.sites.length
    ? h("div.scroll", h("table",
      h("thead", h("tr", ["Domain", "Isi", "SSL", "phpMyAdmin", "Aktif", ""].map((t) => h("th", t)))),
      h("tbody", data.sites.map((s) => row(s, data, page)))))
    : emptyState("Belum ada website", "Daftarkan domain lokal seperti siakad.test. Panel mengurus file hosts, virtual host, dan foldernya.",
      button("Tambah website", add, "primary")));
  page.show(page.heading(data.sites.length > 0 && button("Tambah website", add, "primary")),
    !data.webserver && h("div.notice", windows() ? "XAMPP belum ditemukan, jadi website belum bisa ditambahkan." : "Pasang Nginx atau Apache dari Dasbor sebelum menambah website.",
      h("div.row", h("a.button", { href: "#/dasbor" }, "Buka Dasbor"))),
    table);
  if (page.params.has("baru") && data.webserver) {
    window.history.replaceState(null, "", "#/website");
    add();
  }
}

function row(s, data, page) {
  const patch = (key, done) => async (on) => {
    report(done(on), await api("PATCH", "/api/sites", { [key]: on }, { domain: s.domain }));
    page.reload();
  };
  const detail = s.type === "proxy"
    ? h("span.line.mono", `127.0.0.1:${s.port}`)
    : h("span.path.mono", { title: s.root }, h("bdi", s.root));
  return h("tr", { class: s.enabled ? "" : "off" },
    h("td", s.enabled ? external(siteUrl(s.domain, data.ports, s.ssl), s.domain, "name") : h("span.name", s.domain)),
    h("td", detail, h("span.muted.small", s.type === "php" && s.php ? `PHP ${s.php}` : TYPES[s.type]),
      !s.exists && h("span.tag.bad", "Folder hilang")),
    h("td", toggle(s.ssl, `SSL untuk ${s.domain}`, patch("ssl", (on) => (on ? "SSL aktif. Pasang sertifikat CA dari Pengaturan agar browser percaya." : "SSL dimatikan.")))),
    h("td", h("span.row", toggle(s.pma, `phpMyAdmin untuk ${s.domain}`, patch("pma", (on) => (on ? `pma.${s.domain} aktif.` : `pma.${s.domain} dimatikan.`))),
      s.pma && s.enabled && data.pma && external(siteUrl("pma." + s.domain, data.ports, s.ssl), "Buka"))),
    h("td", toggle(s.enabled, `Aktifkan ${s.domain}`, patch("enabled", (on) => `${s.domain} ${on ? "diaktifkan" : "dinonaktifkan"}.`))),
    h("td.end",
      s.type !== "proxy" && h("a.button.compact", { href: "#/file?path=" + encodeURIComponent(s.root) }, "File"),
      button("Ubah", async () => (await editor(data, s)) && page.reload(), "compact"),
      button("Hapus", async () => (await remove(s)) && page.reload(), "compact danger")));
}

function editor(data, site) {
  const edit = Boolean(site);
  const s = site || { domain: "", type: "php", root: join(data.web_root, ""), php: data.php.at(-1) || "", port: 3000, ssl: false, pma: data.pma };
  let touched = edit;
  const root = h("input.mono", { name: "root", value: s.root, required: true, spellcheck: "false", oninput: () => { touched = true; } });
  const domain = h("input", {
    name: "domain", value: s.domain, required: true, placeholder: "siakad.test", autocapitalize: "off", spellcheck: "false", disabled: edit,
    oninput: () => {
      const name = domain.value.trim().toLowerCase();
      if (!touched) root.value = join(data.web_root, name.split(".")[0]);
      const base = name.split(".")[0].replace(/[^a-z0-9]/g, "_").slice(0, 24);
      if (dbName) { dbName.value = base && "db_" + base; dbUser.value = base; }
      real.hidden = !name.includes(".") || /\.(test|local|lokal|localhost|lan|internal|home|example|invalid)$/.test(name);
    },
  });
  const real = h("p.notice", { hidden: true }, "Akhiran ini bisa jadi dipakai website sungguhan di internet, dan website itu tidak akan bisa dibuka dari komputer ini. Pakai .test agar aman.");
  const type = select("type", Object.entries(TYPES), s.type);
  const phpField = !windows() && field("Versi PHP", select("php", data.php.map((v) => [v, "PHP " + v]), s.php), data.php.length ? null : "PHP belum terpasang. Pasang dari Dasbor.");
  const portField = field("Port aplikasi", h("input", { name: "port", type: "number", min: 1, max: 65535, value: s.port || 3000 }), "Misalnya 3000 untuk Node.js atau 8000 untuk Laravel serve.");
  const sync = () => {
    if (phpField) phpField.hidden = type.value !== "php";
    portField.hidden = type.value !== "proxy";
  };
  type.addEventListener("change", sync);
  sync();

  let dbName, dbUser, dbPass, dbBox, dbCheck;
  if (!edit) {
    dbName = h("input.mono", { name: "db_name" });
    dbUser = h("input.mono", { name: "db_user" });
    dbPass = h("input.mono", { name: "db_password", value: randomPassword() });
    dbBox = h("div.cols", { hidden: true }, field("Nama database", dbName), field("User", dbUser), field("Password", dbPass));
    dbCheck = h("input", { type: "checkbox", name: "with_db", onchange: () => { dbBox.hidden = !dbCheck.checked; } });
  }
  return dialog({
    title: edit ? `Ubah ${s.domain}` : "Tambah website",
    confirm: edit ? "Simpan perubahan" : "Tambah website",
    body: [
      field("Domain lokal", domain), real,
      h("div.cols", field("Jenis", type), phpField, portField),
      field("Folder website", root, "Dibuat otomatis bila belum ada. Untuk Laravel atau CodeIgniter 4, arahkan ke folder public."),
      h("label.check", h("input", { type: "checkbox", name: "ssl", checked: s.ssl }), h("span", "Aktifkan HTTPS", h("small", "Memakai sertifikat lokal buatan panel."))),
      h("label.check", h("input", { type: "checkbox", name: "pma", checked: s.pma }), h("span", "Aktifkan phpMyAdmin", h("small", "Tersedia di pma.nama-domain, hanya dari komputer ini."))),
      !edit && h("label.check", dbCheck, h("span", "Buat database sekalian")), dbBox,
    ],
    submit: async (v) => {
      const payload = { type: v.type, root: v.root, php: v.php, port: Number(v.port), ssl: v.ssl, pma: v.pma };
      if (edit) {
        report(`${s.domain} disimpan.`, await api("PATCH", "/api/sites", payload, { domain: s.domain }));
        return;
      }
      if (v.with_db) await api("POST", "/api/databases", { name: v.db_name, user: v.db_user, password: v.db_password });
      try {
        report(`${v.domain} ditambahkan.`, await api("POST", "/api/sites", { ...payload, domain: v.domain }));
      } catch (error) {
        if (v.with_db) {
          dbCheck.checked = false;
          dbBox.hidden = true;
          error.message += `\nDatabase ${v.db_name} sudah terlanjur dibuat (user ${v.db_user}, password ${v.db_password}).`;
        }
        throw error;
      }
      if (v.with_db) setTimeout(() => credentials(v.db_name, v.db_user, v.db_password), 0);
    },
  });
}

export function credentials(name, user, password) {
  const text = `DB_HOST=127.0.0.1\nDB_DATABASE=${name}\nDB_USERNAME=${user}\nDB_PASSWORD="${password}"`;
  return dialog({
    title: "Database siap dipakai",
    body: [h("p", "Salin ke konfigurasi proyek Anda. Password tidak ditampilkan lagi setelah ini."), h("pre.console", text)],
    confirm: "Salin",
    submit: () => copy(text),
  });
}

function remove(s) {
  return dialog({
    title: `Hapus ${s.domain}?`, confirm: "Hapus website", danger: true,
    body: [h("p", "Virtual host dan baris file hosts untuk domain ini akan dihapus. Database tidak ikut terhapus."),
      s.type !== "proxy" && h("label.check", h("input", { type: "checkbox", name: "files" }), h("span", "Pindahkan juga foldernya ke tempat sampah", h("small.mono", s.root)))],
    submit: async (v) => {
      await api("DELETE", "/api/sites", undefined, { domain: s.domain, files: v.files ? 1 : 0 });
      toast(`${s.domain} dihapus.`);
    },
  });
}
