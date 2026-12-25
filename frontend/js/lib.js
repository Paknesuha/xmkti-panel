// Pembantu bersama: elemen DOM, API, dialog, dan format angka.

const SVG = "http://www.w3.org/2000/svg";

/** h("div.kelas", {atribut}, ...anak) */
export function h(spec, props, ...children) {
  const [tag, ...classes] = spec.split(".");
  const el = document.createElement(tag || "div");
  if (classes.length) el.className = classes.join(" ");
  if (props instanceof Node || typeof props !== "object" || Array.isArray(props)) {
    children.unshift(props);
    props = null;
  }
  for (const [key, value] of Object.entries(props || {})) {
    if (value == null || value === false) continue;
    if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key === "value" || key === "checked" || key === "disabled" || key === "selected") el[key] = value;
    else if (key === "class") el.classList.add(...value.split(" ").filter(Boolean));
    else el.setAttribute(key, value === true ? "" : value);
  }
  el.append(...children.flat(3).filter((c) => c != null && c !== false));
  return el;
}

const PATHS = {
  dash: "M4 5h16v5H4zM4 14h16v5H4zM7.500 7.500h.01M7.500 16.500h.01",
  site: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18ZM3 12h18M12 3c5 5 5 13 0 18M12 3c-5 5-5 13 0 18",
  db: "M4 6c0-4 16-4 16 0s-16 4-16 0v12c0 4 16 4 16 0V6M4 12c0 4 16 4 16 0",
  file: "M6 3h8l5 5v13H6zM14 3v5h5",
  folder: "M3 6h6l2 2.500h10V19H3z",
  php: "M8 8l-4 4 4 4M16 8l4 4-4 4M13.500 6l-3 12",
  backup: "M12 4v11M7.500 10.500 12 15l4.500-4.500M4 15v5h16v-5",
  cron: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18ZM12 7.500V12l3 2",
  log: "M5 6h14M5 10.500h14M5 15h9M5 19.500h6",
  gear: "M4 7h9M17 7h3M4 17h3M11 17h9M15 5v4M9 15v4",
  moon: "M20 14.500A8.500 8.500 0 0 1 9.500 4 8.500 8.500 0 1 0 20 14.500Z",
  power: "M12 3v9M7 6.500a8 8 0 1 0 10 0",
  exit: "M14 4H5v16h9M10 12h11M17.500 8.500 21 12l-3.500 3.500",
  menu: "M4 7h16M4 12h16M4 17h16",
  link: "M9 15 15 9M8 11l-2.500 2.500a3.500 3.500 0 0 0 5 5L13 16M11 8l2.500-2.500a3.500 3.500 0 0 1 5 5L16 13",
};

export function icon(name) {
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("class", "icon");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(SVG, "path");
  for (const [k, v] of Object.entries({ d: PATHS[name], fill: "none", stroke: "currentColor", "stroke-width": "1.8", "stroke-linecap": "round", "stroke-linejoin": "round" })) path.setAttribute(k, v);
  svg.append(path);
  return svg;
}

export function svgEl(tag, attrs) {
  const el = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  return el;
}

// ---------------------------------------------------------------- API

export const session = { platform: "linux", version: "", expired: () => {} };

export async function api(method, path, body, query) {
  const url = path + (query ? "?" + new URLSearchParams(query) : "");
  let reply;
  try {
    reply = await fetch(url, {
      method,
      headers: { "X-XMKTI": "1", ...(body !== undefined ? { "Content-Type": "application/json" } : {}) },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Error("Panel tidak menjawab. Pastikan XMKTI Panel masih berjalan.");
  }
  const data = await reply.json();
  if (!reply.ok) {
    if (reply.status === 401) session.expired();
    throw new Error(data.error || "Permintaan gagal.");
  }
  return data;
}

/** Unggah file mentah dengan laporan kemajuan 0..1. */
export function upload(path, query, file, progress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", path + "?" + new URLSearchParams(query));
    xhr.setRequestHeader("X-XMKTI", "1");
    xhr.upload.onprogress = (e) => e.lengthComputable && progress?.(e.loaded / e.total);
    xhr.onload = () => {
      let data = {};
      try { data = JSON.parse(xhr.responseText); } catch { /* ditangani lewat status */ }
      if (xhr.status === 200) resolve(data);
      else reject(new Error(data.error || "Unggahan gagal."));
    };
    xhr.onerror = () => reject(new Error("Unggahan terputus."));
    xhr.send(file);
  });
}

// ---------------------------------------------------------------- umpan balik

export function toast(text, bad = false) {
  const el = h("div.toast", { class: bad ? "bad" : "", ...(bad ? { role: "alert" } : {}) }, text);
  const box = document.getElementById("toasts");
  box.append(el);
  while (box.childElementCount > 3) box.firstChild.remove();
  setTimeout(() => el.remove(), bad ? 12000 : 3500);
}

export const fail = (error) => toast(error.message || String(error), true);

/** Bungkus aksi tombol: tandai sibuk dan tampilkan kesalahan. */
export function busy(work) {
  return async (event) => {
    const el = event.currentTarget;
    if (el.disabled) return;
    el.disabled = true;
    el.setAttribute("aria-busy", "true");
    try {
      await work(event);
    } catch (error) {
      fail(error);
    } finally {
      el.disabled = false;
      el.removeAttribute("aria-busy");
    }
  };
}

export function button(label, onclick, cls = "") {
  return h("button", { type: "button", class: cls, onclick: busy(onclick) }, label);
}

export function toggle(checked, label, onchange) {
  const input = h("input", { type: "checkbox", role: "switch", checked, "aria-label": label });
  input.addEventListener("change", async () => {
    input.disabled = true;
    try {
      await onchange(input.checked);
    } catch (error) {
      input.checked = !input.checked;
      fail(error);
    } finally {
      input.disabled = false;
    }
  });
  return h("span.switch", input, h("span"));
}

/**
 * Dialog formulir. ``submit(values, form)`` yang gagal menampilkan pesan di dalam dialog.
 * Mengembalikan true jika berhasil, false jika dibatalkan.
 */
export function dialog({ title, body = [], confirm = "Simpan", danger = false, submit }) {
  return new Promise((resolve) => {
    const error = h("p.notice.bad", { hidden: true, role: "alert" });
    const send = h("button.primary", { type: "submit", class: danger ? "danger" : "" }, confirm);
    const form = h("form.form", h("h2", title), ...body, error,
      h("div.actions", h("button", { type: "button", onclick: () => box.close() }, "Batal"), send));
    const box = h("dialog", { "aria-label": title }, form);
    let result = false;
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      send.disabled = true;
      send.setAttribute("aria-busy", "true");
      error.hidden = true;
      try {
        await submit?.(values(form), form);
        result = true;
        box.close();
      } catch (problem) {
        error.textContent = problem.message;
        error.hidden = false;
        error.scrollIntoView({ block: "nearest" });
      }
      send.disabled = false;
      send.removeAttribute("aria-busy");
    });
    box.addEventListener("close", () => { box.remove(); resolve(result); });
    document.body.append(box);
    box.showModal();
  });
}

export const confirm = (title, text, label, submit) =>
  dialog({ title, body: [h("p", text)], confirm: label, danger: true, submit });

export function values(form) {
  const out = {};
  for (const el of form.elements) {
    if (!el.name) continue;
    if (el.type === "checkbox" && el.dataset.list) {
      out[el.name] ||= [];
      if (el.checked) out[el.name].push(el.value);
    } else out[el.name] = el.type === "checkbox" ? el.checked : el.value;
  }
  return out;
}

export function field(label, control, hint) {
  return h("label.field", label, control, hint && h("small", hint));
}

export function select(name, options, value) {
  return h("select", { name }, options.map(([v, text]) => h("option", { value: v, selected: v === value }, text)));
}

/** Tampilkan keluaran pekerjaan latar sampai selesai. */
export async function follow(job) {
  const out = h("pre.console");
  const state = h("p.muted", { role: "status" }, "Sedang berjalan. Jendela ini boleh ditutup, prosesnya tetap lanjut.");
  const box = h("dialog", { "aria-label": job.title }, h("div.form", h("h2", job.title), state, out,
    h("div.actions", h("button", { type: "button", onclick: () => box.close() }, "Tutup"))));
  box.addEventListener("close", () => box.remove());
  document.body.append(box);
  box.showModal();
  for (;;) {
    if (out.textContent !== job.output) {
      out.textContent = job.output;
      out.scrollTop = out.scrollHeight;
    }
    if (job.status !== "running") break;
    await new Promise((r) => setTimeout(r, 700));
    job = await api("GET", "/api/job", undefined, { id: job.id });
  }
  const ok = job.status === "done";
  state.textContent = ok ? "Selesai." : "Gagal. Baca pesan terakhir di bawah.";
  if (!box.isConnected) toast(`${job.title}: ${ok ? "selesai" : "gagal"}.`, !ok);
  return ok;
}

// ---------------------------------------------------------------- format

const decimal = new Intl.NumberFormat("id-ID", { maximumFractionDigits: 1 });

export function size(bytes) {
  const units = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  while (bytes >= 1024 && i < units.length - 1) { bytes /= 1024; i++; }
  return `${decimal.format(bytes)} ${units[i]}`;
}
export const percent = (n) => `${decimal.format(n)}%`;
export const date = (seconds) =>
  new Date(seconds * 1000).toLocaleString("id-ID", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });

export function randomPassword(length = 16) {
  const alphabet = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789";
  const bytes = crypto.getRandomValues(new Uint32Array(length));
  return [...bytes].map((n) => alphabet[n % alphabet.length]).join("");
}

export async function copy(text) {
  await navigator.clipboard.writeText(text);
  toast("Disalin.");
}

export function siteUrl(domain, ports, secure) {
  const port = secure ? ports.https : ports.http;
  return `${secure ? "https" : "http"}://${domain}${port === (secure ? 443 : 80) ? "" : ":" + port}/`;
}

export const external = (url, text, cls = "") => h("a", { href: url, target: "_blank", rel: "noreferrer", class: cls }, text);

export function emptyState(title, text, ...actions) {
  return h("div.empty-state", h("h3", title), h("p", text), actions.length ? h("div.row", actions) : null);
}
