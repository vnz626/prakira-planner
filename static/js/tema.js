// Tema terang/gelap. Tanpa pilihan, tema mengikuti setelan perangkat ("Otomatis").
// - [data-ganti-tema]          : tombol cepat di sidebar/top bar (bergantian terang <-> gelap)
// - [data-pilih-tema=auto|...]  : pilihan di halaman Profil
(function () {
  "use strict";

  const akar = document.documentElement;
  const media = window.matchMedia("(prefers-color-scheme: dark)");

  function pilihanTersimpan() {
    try { return localStorage.getItem("prakira-tema") || "auto"; } catch (e) { return "auto"; }
  }

  function temaSekarang() {
    return akar.getAttribute("data-theme") || (media.matches ? "dark" : "light");
  }

  function terapkan(pilihan) {
    if (pilihan === "light" || pilihan === "dark") akar.setAttribute("data-theme", pilihan);
    else akar.removeAttribute("data-theme");
    try {
      if (pilihan === "auto") localStorage.removeItem("prakira-tema");
      else localStorage.setItem("prakira-tema", pilihan);
    } catch (e) {}
    perbaruiTombol();
  }

  function perbaruiTombol() {
    const gelap = temaSekarang() === "dark";
    document.querySelectorAll("[data-ikon-tema]").forEach(function (ikon) {
      ikon.classList.toggle("ti-moon", !gelap);
      ikon.classList.toggle("ti-sun", gelap);
    });
    document.querySelectorAll("[data-label-tema]").forEach(function (label) {
      label.textContent = gelap ? "Mode terang" : "Mode gelap";
    });
    document.querySelectorAll("[data-ganti-tema]").forEach(function (tombol) {
      tombol.setAttribute("aria-pressed", String(gelap));
    });
    const pilihan = pilihanTersimpan();
    document.querySelectorAll("[data-pilih-tema]").forEach(function (tombol) {
      tombol.setAttribute("aria-pressed", String(tombol.dataset.pilihTema === pilihan));
    });
  }

  document.querySelectorAll("[data-ganti-tema]").forEach(function (tombol) {
    tombol.addEventListener("click", function () {
      terapkan(temaSekarang() === "dark" ? "light" : "dark");
    });
  });
  document.querySelectorAll("[data-pilih-tema]").forEach(function (tombol) {
    tombol.addEventListener("click", function () { terapkan(tombol.dataset.pilihTema); });
  });

  media.addEventListener("change", perbaruiTombol);
  perbaruiTombol();
})();
