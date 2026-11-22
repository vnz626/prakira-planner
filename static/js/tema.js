// Tombol mode gelap/terang. Tanpa pilihan, tema mengikuti setelan perangkat.
(function () {
  "use strict";

  const akar = document.documentElement;
  const media = window.matchMedia("(prefers-color-scheme: dark)");

  function temaSekarang() {
    return akar.getAttribute("data-theme") || (media.matches ? "dark" : "light");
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
  }

  document.querySelectorAll("[data-ganti-tema]").forEach(function (tombol) {
    tombol.addEventListener("click", function () {
      const baru = temaSekarang() === "dark" ? "light" : "dark";
      akar.setAttribute("data-theme", baru);
      try { localStorage.setItem("sks-tema", baru); } catch (e) {}
      perbaruiTombol();
    });
  });

  media.addEventListener("change", perbaruiTombol);
  perbaruiTombol();
})();
