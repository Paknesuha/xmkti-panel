import { api, button, confirm, date, dialog, emptyState, fail, field, h, icon, session, size, toast, upload } from "../lib.js";

let clipboard = null; // {move, paths}
const ARCHIVE = /\.(zip|tar|tgz|tar\.(gz|bz2|xz))$/i;
const BINARY = /\.(png|jpe?g|gif|webp|ico|pdf|zip|gz|tgz|tar|rar|7z|mp[34]|woff2?|ttf|exe|dll|so|sqlite|db|docx?|xlsx?|pptx?)$/i;
const slash = () => (session.platform === "windows" ? "\\" : "/");
const under = (folder, name) => (folder.endsWith(slash()) ? folder : folder + slash()) + name;

export default async function files(page) {
  const data = await api("GET", "/api/files", undefined, page.params.get("path") ? { path: page.params.get("path") } : undefined);
  const go = (path) => { location.hash = "#/file?path=" + encodeURIComponent(path); };
  const act = async (body, done) => {
    await api("POST", "/api/files", body);
    toast(done);
    page.reload();
  };
  const chosen = new Set();
  const bar = h("div.selection", { hidden: true });
  const paths = () => [...chosen].map((n) => under(data.path, n));
  const sync = () => {
    bar.hidden = !chosen.size && !clipboard;
    bar.replaceChildren(...[
      chosen.size > 0 && h("strong", `${chosen.size} dipilih`),
      chosen.size > 0 && button("Salin", () => { clipboard = { move: false, paths: paths() }; sync(); }, "compact"),
      chosen.size > 0 && button("Pindahkan", () => { clipboard = { move: true, paths: paths() }; sync(); }, "compact"),
      chosen.size > 0 && button("Kompres", () => dialog({
        title: "Kompres menjadi zip", confirm: "Kompres",
        body: [field("Nama file", h("input", { name: "name", required: true, value: `${chosen.size === 1 ? [...chosen][0] : "arsip"}.zip` }))],
        submit: (v) => act({ action: "compress", paths: paths(), name: v.name }, "Arsip dibuat."),
      }), "compact"),
      chosen.size > 0 && button("Hapus", () => confirm(`Hapus ${chosen.size} item?`, "Item dipindahkan ke tempat sampah dan masih bisa dikembalikan.", "Pindahkan ke tempat sampah",
        () => act({ action: "delete", paths: paths() }, "Dipindahkan ke tempat sampah.")), "compact danger"),
      clipboard && button(`Tempel ${clipboard.paths.length} item di sini`, async () => {
        const { move, paths: list } = clipboard;
        await act({ action: move ? "move" : "copy", paths: list, path: data.path }, move ? "Dipindahkan." : "Disalin.");
        clipboard = null;
      }, "compact primary"),
      clipboard && button("Batal", () => { clipboard = null; sync(); }, "compact plain"),
    ].filter(Boolean));
  };

  const open = (item) => {
    const path = under(data.path, item.name);
    if (item.dir) go(path);
    else if (BINARY.test(item.name)) download(path);
    else edit(path);
  };
  const line = (item) => {
    const path = under(data.path, item.name);
    const check = h("input", { type: "checkbox", "aria-label": `Pilih ${item.name}`, onchange: () => { check.checked ? chosen.add(item.name) : chosen.delete(item.name); sync(); } });
    return h("tr", { class: item.dir ? "dir" : "" },
      h("td", check),
      h("td", h("span.row", icon(item.dir ? "folder" : "file"), h("button.open", { type: "button", onclick: () => open(item) }, item.name), item.link && h("span.tag", "tautan"))),
      h("td.num", item.dir ? "" : size(item.size)),
      h("td.muted", date(item.mtime)),
      data.chmod && h("td.mono", item.mode),
      h("td.end",
        ARCHIVE.test(item.name) && button("Ekstrak", () => act({ action: "extract", path }, "Arsip diekstrak ke folder baru."), "compact"),
        !item.dir && button("Unduh", () => download(path), "compact"),
        button("Ganti nama", () => dialog({
          title: "Ganti nama", confirm: "Ganti nama", body: [field("Nama baru", h("input", { name: "name", required: true, value: item.name }))],
          submit: (v) => act({ action: "rename", path, name: v.name }, "Nama diganti."),
        }), "compact"),
        data.chmod && button("Izin", () => dialog({
          title: `Izin ${item.name}`, confirm: "Simpan izin",
          body: [field("Kode izin", h("input.mono", { name: "mode", required: true, pattern: "[0-7]{3}", value: item.mode }), "755 lazim untuk folder, 644 untuk file.")],
          submit: (v) => act({ action: "chmod", path, mode: v.mode }, "Izin disimpan."),
        }), "compact")));
  };

  const picker = h("input", { type: "file", multiple: true, hidden: true, onchange: () => send([...picker.files]) });
  const progress = h("progress", { max: 1, value: 0, hidden: true, "aria-label": "Kemajuan unggahan" });
  const send = async (list) => {
    progress.hidden = false;
    let ok = 0;
    for (const file of list) {
      progress.value = 0;
      const put = (overwrite) => upload("/api/files/upload", { path: data.path, name: file.name, overwrite }, file, (p) => { progress.value = p; });
      try {
        if (data.items.some((i) => i.name === file.name && !i.dir)) {
          if (!(await confirm(`Timpa ${file.name}?`, "File dengan nama ini sudah ada. Isi lamanya akan hilang.", "Timpa file", () => put(1)))) continue;
        } else await put(0);
        ok++;
      } catch (error) {
        fail(new Error(`${file.name}: ${error.message}`));
      }
    }
    progress.hidden = true;
    if (ok) toast(`${ok} file diunggah.`);
    page.reload();
  };
  const make = (action, title) => () => dialog({
    title, confirm: "Buat", body: [field("Nama", h("input", { name: "name", required: true }))],
    submit: (v) => act({ action, path: data.path, name: v.name }, `${v.name} dibuat.`),
  });

  const box = h("section.block", {
    ondragover: (e) => { if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); box.classList.add("drop"); } },
    ondragleave: (e) => box.contains(e.relatedTarget) || box.classList.remove("drop"),
    ondrop: (e) => { e.preventDefault(); box.classList.remove("drop"); send([...e.dataTransfer.items].filter((i) => !i.webkitGetAsEntry?.()?.isDirectory).map((i) => i.getAsFile()).filter(Boolean)); },
  },
  h("header", crumbs(data, go), h("span.grow"), data.parent && button("Naik", () => go(data.parent), "compact")),
  progress, bar,
  data.items.length
    ? h("div.scroll", h("table.files",
      h("thead", h("tr", h("th", h("input", { type: "checkbox", "aria-label": "Pilih semua", onchange: (e) => {
        chosen.clear();
        for (const el of box.querySelectorAll("tbody input")) el.checked = e.target.checked;
        if (e.target.checked) data.items.forEach((i) => chosen.add(i.name));
        sync();
      } })), h("th", "Nama"), h("th.num", "Ukuran"), h("th", "Diubah"), data.chmod && h("th", "Izin"), h("th", ""))),
      h("tbody", data.items.map(line))))
    : emptyState("Folder ini kosong", "Seret file ke sini, atau pakai tombol Unggah."));
  sync();

  page.show(page.heading(
    button("Tempat sampah", () => trash(page)),
    button("Folder baru", make("mkdir", "Folder baru")),
    button("File baru", make("touch", "File baru")),
    button("Unggah", () => picker.click(), "primary")), picker,
  data.truncated && h("div.notice", "Hanya 5.000 item pertama yang ditampilkan."), box);
}

function crumbs(data, go) {
  const root = [...data.roots].sort((a, b) => b.length - a.length).find((r) => data.path === r || data.path.startsWith(under(r, "")));
  const parts = data.path.slice(root.length).split(slash()).filter(Boolean);
  const nav = h("nav.crumbs", { "aria-label": "Lokasi folder" });
  if (data.roots.length > 1) {
    const pick = h("select", { "aria-label": "Folder utama", onchange: () => go(pick.value) }, data.roots.map((r) => h("option", { value: r, selected: r === root }, r)));
    nav.append(pick);
  } else nav.append(h("button", { type: "button", onclick: () => go(root) }, root));
  let path = root;
  for (const part of parts) {
    const target = (path = under(path, part));
    nav.append(slash(), h("button", { type: "button", onclick: () => go(target) }, part));
  }
  return nav;
}

function download(path) {
  h("a", { href: "/api/files/download?path=" + encodeURIComponent(path), download: "" }).click();
}

async function edit(path) {
  let file;
  try {
    file = await api("GET", "/api/files/text", undefined, { path });
  } catch (error) {
    return fail(error);
  }
  const eol = file.text.includes("\r\n") ? "\r\n" : "\n";
  let saved = file.text.replaceAll("\r\n", "\n");
  const gutter = h("pre", { "aria-hidden": "true" });
  const area = h("textarea", { spellcheck: "false", autocapitalize: "off", "aria-label": "Isi file", wrap: "off" });
  const status = h("span.muted.small", { role: "status" });
  let lines = 0;
  const sync = () => {
    const count = area.value.split("\n").length;
    if (count !== lines) gutter.textContent = Array.from({ length: (lines = count) }, (_, i) => i + 1).join("\n");
    gutter.scrollTop = area.scrollTop;
    status.textContent = area.value === saved ? "Tersimpan" : "Belum disimpan";
  };
  const save = async () => {
    const text = area.value;
    const result = await api("POST", "/api/files", { action: "write", path: file.path, text: eol === "\n" ? text : text.replaceAll("\n", eol), mtime: file.mtime });
    file.mtime = result.mtime;
    saved = text;
    sync();
  };
  const close = async () => {
    if (area.value === saved || (await confirm("Buang perubahan?", "Perubahan yang belum disimpan akan hilang.", "Buang perubahan"))) box.close();
  };
  area.addEventListener("input", sync);
  area.addEventListener("scroll", () => { gutter.scrollTop = area.scrollTop; });
  area.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
      event.preventDefault();
      save().catch(fail);
    } else if (event.key === "Tab" && !event.shiftKey && !event.ctrlKey && !event.altKey) {
      event.preventDefault();
      // execCommand menjaga riwayat Undo milik browser.
      if (!document.execCommand("insertText", false, "    ")) area.setRangeText("    ", area.selectionStart, area.selectionEnd, "end");
    }
  });
  const box = h("dialog.editor", { "aria-label": "Sunting file" }, h("form", { onsubmit: (e) => e.preventDefault() },
    h("header", h("span.path.mono.grow", { title: file.path }, file.path), status,
      button("Tutup", close), button("Simpan", save, "primary")),
    h("div.code", gutter, area)));
  box.addEventListener("cancel", (event) => { event.preventDefault(); close(); });
  box.addEventListener("close", () => box.remove());
  document.body.append(box);
  area.value = saved;
  sync();
  box.showModal();
  area.focus();
  area.setSelectionRange(0, 0);
}

async function trash(page) {
  const items = await api("GET", "/api/trash");
  const box = h("dialog", { "aria-label": "Tempat sampah" }, h("div.form", h("h2", "Tempat sampah"),
    items.length
      ? h("div.scroll", h("table", h("tbody", items.map((i) => h("tr", h("td", h("span.path.mono", { title: i.path }, h("bdi", i.path)), h("span.muted.small", date(i.time))),
        h("td.end", button("Kembalikan", async () => {
          await api("POST", "/api/trash", { id: i.id });
          toast("Dikembalikan ke lokasi asal.");
          box.close();
          page.reload();
        }, "compact")))))))
      : h("p.muted", "Kosong. File yang dihapus dari panel muncul di sini."),
    h("div.actions",
      items.length > 0 && button("Kosongkan", () => confirm("Kosongkan tempat sampah?", `${items.length} item akan hilang permanen.`, "Hapus permanen", async () => {
        await api("DELETE", "/api/trash");
        toast("Tempat sampah dikosongkan.");
        box.close();
      }), "danger"),
      h("button", { type: "button", onclick: () => box.close() }, "Tutup"))));
  box.addEventListener("close", () => box.remove());
  document.body.append(box);
  box.showModal();
}
