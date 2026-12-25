// Dijalankan sebelum halaman digambar agar tidak berkedip saat mode gelap.
(() => {
  const saved = localStorage.getItem("xmkti-theme");
  const dark = saved ? saved === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.dataset.theme = dark ? "dark" : "light";
})();
