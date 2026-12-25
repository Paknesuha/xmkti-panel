import { api, busy, confirm, fail, h, icon, session } from "./lib.js";
import dashboard from "./pages/dashboard.js";
import sites from "./pages/sites.js";
import database from "./pages/database.js";
import files from "./pages/files.js";
import php from "./pages/php.js";
import backup from "./pages/backup.js";
import cron from "./pages/cron.js";
import logs from "./pages/logs.js";
import settings from "./pages/settings.js";

const app = document.getElementById("app");
const PAGES = [
  ["dasbor", "Dasbor", "dash", dashboard],
  ["website", "Website", "site", sites],
  ["database", "Database", "db", database],
  ["file", "File", "folder", files],
  ["php", "PHP", "php", php],
  ["backup", "Backup", "backup", backup],
  ["cron", "Tugas terjadwal", "cron", cron, "linux"],
  ["log", "Log", "log", logs],
  ["pengaturan", "Pengaturan", "gear", settings],
];

let leave = null; // fungsi pembersih halaman yang sedang dibuka
let turn = 0;

function footer() {
  return h("footer.foot",
    h("span", h("a", { href: "https://smktiannajiyah.sch.id", target: "_blank", rel: "noreferrer" }, "smktiannajiyah.sch.id")),
    h("span", `XMKTI Panel ${session.version}, dibuat oleh `,
      h("a", { href: "https://github.com/Paknesuha/xmkti-panel", target: "_blank", rel: "noreferrer" }, "paknesuha"), ", lisensi MIT"));
}

const brand = () => h("div.brand", h("img", { src: "/icon.svg", alt: "" }), "XMKTI Panel");

function gate(first) {
  leave?.();
  leave = null;
  const error = h("p.notice.bad", { hidden: true, role: "alert" });
  const password = h("input", { type: "password", name: "password", required: true, minlength: first ? 8 : null, autocomplete: first ? "new-password" : "current-password" });
  const again = first && h("input", { type: "password", required: true, autocomplete: "new-password" });
  const send = h("button.primary", { type: "submit" }, first ? "Buat password dan masuk" : "Masuk");
  const form = h("form.form", {
    onsubmit: async (event) => {
      event.preventDefault();
      error.hidden = true;
      send.disabled = true;
      try {
        if (first && password.value !== again.value) throw new Error("Kedua password tidak sama.");
        await api("POST", first ? "/api/setup" : "/api/login", { password: password.value });
        start();
      } catch (problem) {
        error.textContent = problem.message;
        error.hidden = false;
        send.disabled = false;
      }
    },
  }, brand(),
  first && h("p.muted", "Buat password untuk panel ini. Panel bisa mengubah file dan database, jadi jangan dibagikan."),
  h("label.field", "Password", password, first && h("small", "Minimal 8 karakter.")),
  first && h("label.field", "Ulangi password", again), error, send);
  app.replaceChildren(h("div.gate", h("main", form), footer()));
  password.focus();
}

function shell() {
  const pages = PAGES.filter(([, , , , only]) => !only || only === session.platform);
  const nav = h("nav.nav", { "aria-label": "Menu utama" }, pages.map(([id, label, glyph]) => h("a", { href: "#/" + id }, icon(glyph), label)));
  const side = h("aside.side",
    h("div.row", brand(), h("button.menu-toggle.plain", { type: "button", "aria-label": "Buka menu", onclick: () => side.classList.toggle("open") }, icon("menu"))),
    nav,
    h("div.side-end",
      h("button.plain", {
        type: "button", onclick: () => {
          const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
          document.documentElement.dataset.theme = next;
          localStorage.setItem("xmkti-theme", next);
        },
      }, icon("moon"), "Ganti tema"),
      h("button.plain", { type: "button", onclick: busy(async () => { await api("POST", "/api/logout", {}); gate(false); }) }, icon("exit"), "Keluar"),
      h("button.plain.danger", { type: "button", onclick: busy(shutdown) }, icon("power"), "Matikan panel")));
  const page = h("main.page", { id: "page", tabindex: "-1" });
  app.replaceChildren(h("div.shell", side, h("div.main", page, footer())));
  return { nav, side, page };
}

async function shutdown() {
  const done = await confirm("Matikan panel?", "Panel berhenti memakai memori. Website dan database tetap berjalan.", "Matikan panel",
    () => api("POST", "/api/shutdown", {}));
  if (!done) return;
  leave?.();
  leave = null;
  removeEventListener("hashchange", render);
  app.replaceChildren(h("div.gate", h("main", h("div.form", brand(), h("p", "Panel sudah dimatikan. Tab ini boleh ditutup."),
    h("p.muted", "Untuk memakainya lagi, buka XMKTI Panel dari komputer Anda."))), footer()));
}

let frame;

async function render() {
  const [id, query = ""] = (location.hash.slice(2) || "dasbor").split("?");
  const found = PAGES.find(([key, , , , only]) => key === id && (!only || only === session.platform)) || PAGES[0];
  const mine = ++turn;
  leave?.();
  leave = null;
  frame.side.classList.remove("open");
  for (const link of frame.nav.children) {
    if (link.getAttribute("href") === "#/" + found[0]) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  document.title = `${found[1]} - XMKTI Panel`;
  const heading = (...actions) => h("div.head", h("h1", found[1]), actions);
  const page = {
    root: frame.page,
    heading,
    params: new URLSearchParams(query),
    alive: () => mine === turn,
    /** Ganti isi halaman, kecuali pengguna sudah pindah. */
    show: (...nodes) => mine === turn && frame.page.replaceChildren(...nodes.flat().filter(Boolean)),
    onLeave: (fn) => { if (mine === turn) leave = fn; else fn(); },
    /** Muat ulang selama menu yang sama masih terbuka, walaupun isinya sudah digambar ulang. */
    reload: () => frame.page.dataset.id === found[0] && render(),
  };
  if (!frame.page.childElementCount || frame.page.dataset.id !== found[0]) page.show(heading(), h("p.muted", "Memuat..."));
  frame.page.dataset.id = found[0];
  try {
    await found[3](page);
  } catch (error) {
    page.show(heading(), h("div.notice.bad", error.message, h("div.row", h("button", { type: "button", onclick: render }, "Coba lagi"))));
  }
}

function start() {
  frame = shell();
  removeEventListener("hashchange", render);
  addEventListener("hashchange", render);
  render();
}

session.expired = () => { if (document.querySelector(".shell")) gate(false); };

try {
  const info = await api("GET", "/api/session");
  Object.assign(session, { platform: info.platform, version: info.version });
  if (info.active) start();
  else gate(!info.configured);
} catch (error) {
  fail(error);
}
