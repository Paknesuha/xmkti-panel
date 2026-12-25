import { api, button, emptyState, external, follow, h, percent, siteUrl, size, svgEl, toast, toggle, session } from "../lib.js";

const POLL = 4000;
const history = { cpu: [], ram: [] }; // bertahan saat pindah halaman

export default async function dashboard(page) {
  const rack = h("section.rack", { "aria-label": "Layanan" });
  const meters = h("section.gauges", { "aria-label": "Pemakaian komputer" });
  const info = h("span.muted.small");
  const siteBox = h("section.block");
  const notice = h("div.notice", { hidden: true });
  let last = "";

  const refresh = async (force) => {
    const [data, system] = await Promise.all([api("GET", "/api/overview"), api("GET", "/api/system")]);
    if (!page.alive()) return;
    drawMeters(meters, system);
    info.textContent = `${system.hostname}, ${system.os}, menyala ${uptime(system.uptime)}`;
    const key = JSON.stringify([data.services, data.webserver, data.sites, data.pma]);
    if (key === last && !force) return;
    // Jangan menggambar ulang saat ada aksi berjalan atau fokus keyboard ada di rak.
    if (!force && last && (rack.querySelector("[aria-busy], input:disabled") || rack.contains(document.activeElement))) return;
    last = key;
    rack.replaceChildren(...data.services.map((s) => unit(s, data, () => refresh(true))));
    drawSites(siteBox, data);
    const missing = session.platform === "windows" && !data.webserver;
    notice.hidden = !missing;
    if (missing) {
      notice.replaceChildren("XAMPP belum ditemukan di komputer ini. Pasang XAMPP, atau isi lokasinya di Pengaturan.",
        h("div.row", external("https://www.apachefriends.org/download.html", "Unduh XAMPP", "button"), h("a.button", { href: "#/pengaturan" }, "Buka Pengaturan")));
    }
    return data;
  };

  const first = await refresh(true);
  page.show(page.heading(info), notice, rack, meters, siteBox);
  if (first?.job) follow(first.job).then(() => refresh(true)).catch(() => {});

  const timer = setInterval(() => document.hidden || refresh(false).catch(() => {}), POLL);
  page.onLeave(() => clearInterval(timer));
}

function unit(s, data, refresh) {
  const act = (action, done) => async () => {
    await api("POST", "/api/service", { id: s.id, action });
    toast(`${s.name} ${done}.`);
    await refresh();
  };
  const web = data.webservers.includes(s.id);
  const standby = web && data.webservers.length > 1 && data.webserver !== s.id;
  const actions = [];

  if (!s.installed) {
    for (const name of s.install) {
      const label = s.install.length > 1 ? "Pasang " + { mariadb: "MariaDB", mysql: "MySQL" }[name] : "Pasang";
      actions.push(button(label, async () => {
        follow(await api("POST", "/api/install", { component: name })).then(refresh, refresh);
      }, "compact go"));
    }
  } else if (s.app) {
    if (s.id === "phpmyadmin" && session.platform === "windows") {
      actions.push(external(siteUrl("localhost", data.ports) + "phpmyadmin/", "Buka", "button compact"));
    }
  } else if (standby && !s.active) {
    actions.push(button("Jadikan web server utama", async () => {
      const result = await api("POST", "/api/webserver", { name: s.id });
      toast([`${s.name} sekarang menjadi web server utama.`, ...result.warnings].join("\n"));
      await refresh();
    }, "compact"));
  } else if (s.active) {
    actions.push(button("Mulai ulang", act("restart", "dimulai ulang"), "compact"), button("Hentikan", act("stop", "dihentikan"), "compact"));
  } else {
    actions.push(button("Jalankan", act("start", "berjalan"), "compact go"));
  }

  const state = !s.installed ? "Belum terpasang" : s.app ? "Terpasang" : s.active ? "Berjalan" : s.failed ? "Gagal berjalan" : "Berhenti";
  const lamp = !s.installed ? "empty" : s.app ? "ready" : s.active ? "on" : s.failed ? "failed" : "";
  return h("div.unit", { class: lamp },
    h("span.lamp", { "aria-hidden": "true" }),
    h("div", h("div.title", s.name), h("div.sub", `${s.role}, ${state.toLowerCase()}`)),
    h("div.jacks",
      s.ports.map((p) => h("span.jack", { title: `Port ${p}` }, String(p))),
      s.socket && s.active && h("code", s.socket),
      s.pid > 0 && h("span", `PID ${s.pid}`)),
    s.can_autostart && s.installed
      ? h("div.auto", toggle(s.enabled, `Nyalakan ${s.name} saat komputer dihidupkan`, async (on) => {
        await api("POST", "/api/service", { id: s.id, action: on ? "enable" : "disable" });
        toast(on ? `${s.name} akan menyala otomatis saat boot.` : `${s.name} tidak lagi menyala saat boot.`);
      }), "Saat boot")
      : h("span"),
    h("div.acts", actions));
}

function drawMeters(box, s) {
  const ram = (100 * s.memory.used) / s.memory.total;
  const disk = (100 * s.disk.used) / s.disk.total;
  for (const [key, value] of [["cpu", s.cpu], ["ram", ram]]) {
    history[key].push(value);
    if (history[key].length > 60) history[key].shift();
  }
  const bar = h("progress", { max: 100, value: disk, "aria-label": "Disk terpakai", class: disk > 90 ? "high" : "" });
  box.replaceChildren(
    gauge("CPU", percent(s.cpu), `${s.cores} inti`, spark(history.cpu, "Riwayat CPU")),
    gauge("RAM", percent(ram), `${size(s.memory.used)} dari ${size(s.memory.total)}`, spark(history.ram, "Riwayat RAM")),
    gauge("Disk", percent(disk), `${size(s.disk.total - s.disk.used)} tersisa dari ${size(s.disk.total)}`, bar));
}

const gauge = (name, value, note, chart) =>
  h("div.gauge", h("div.top", h("h2", name), h("strong", value)), chart, h("div.muted.small", note));

function spark(points, label) {
  const svg = svgEl("svg", { viewBox: "0 0 59 100", preserveAspectRatio: "none", role: "img", "aria-label": `${label}, terakhir ${percent(points.at(-1))}` });
  const start = 60 - points.length;
  const line = points.map((v, i) => `${start + i},${98 - v * 0.96}`);
  if (line.length === 1) line.unshift(`${start - 1},${line[0].split(",")[1]}`);
  svg.append(svgEl("line", { x1: 0, x2: 59, y1: 99, y2: 99, class: "base" }),
    svgEl("polygon", { points: `${line[0].split(",")[0]},99 ${line.join(" ")} 59,99`, class: "area" }),
    svgEl("polyline", { points: line.join(" "), class: "line" }));
  return svg;
}

function drawSites(box, data) {
  const list = data.sites.filter((s) => s.enabled);
  box.replaceChildren(h("header", h("h2", "Website aktif"), h("a.button.compact", { href: "#/website" }, "Kelola website")),
    list.length
      ? h("div.scroll", h("table", h("tbody", list.map((s) => h("tr",
        h("td", external(siteUrl(s.domain, data.ports, s.ssl), s.domain, "name")),
        h("td", h("span.path.mono", { title: s.root }, h("bdi", s.type === "proxy" ? `127.0.0.1:${s.port}` : s.root))),
        h("td.end", s.pma && data.pma && external(siteUrl("pma." + s.domain, data.ports, s.ssl), "phpMyAdmin")))))))
      : emptyState("Belum ada website", "Tambahkan domain lokal seperti siakad.test, lalu arahkan ke folder proyek Anda.",
        h("a.button.primary", { href: "#/website?baru" }, "Tambah website")));
}

function uptime(seconds) {
  const days = Math.floor(seconds / 86400), hours = Math.floor((seconds % 86400) / 3600), minutes = Math.floor((seconds % 3600) / 60);
  return days ? `${days} hari ${hours} jam` : hours ? `${hours} jam ${minutes} menit` : `${minutes} menit`;
}
