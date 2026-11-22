// Perilaku UI umum: membuka/menutup dialog dan konfirmasi sebelum menghapus.
(function () {
  "use strict";

  // Tombol [data-buka-dialog="id"] membuka <dialog id="id">
  document.addEventListener("click", function (e) {
    const pembuka = e.target.closest("[data-buka-dialog]");
    if (pembuka) {
      const dialog = document.getElementById(pembuka.dataset.bukaDialog);
      if (dialog && typeof dialog.showModal === "function") {
        dialog.showModal();
        const tab = pembuka.dataset.tab;
        if (tab) dialog.dispatchEvent(new CustomEvent("pilih-tab", { detail: tab }));
      }
      return;
    }
    if (e.target.closest("[data-tutup-dialog]")) {
      const dialog = e.target.closest("dialog");
      if (dialog) dialog.close();
      return;
    }
    // Klik di luar isi dialog (di backdrop) menutup dialog
    if (e.target.tagName === "DIALOG" && e.target.classList.contains("lembar")) {
      const kotak = e.target.getBoundingClientRect();
      const diLuar = e.clientX < kotak.left || e.clientX > kotak.right || e.clientY < kotak.top || e.clientY > kotak.bottom;
      if (diLuar) e.target.close();
    }
  });

  // Dialog yang harus langsung terbuka (misalnya form gagal validasi)
  document.querySelectorAll("dialog[data-buka-otomatis]").forEach(function (dialog) {
    if (typeof dialog.showModal === "function") {
      dialog.showModal();
      const tab = dialog.dataset.bukaOtomatis;
      if (tab) dialog.dispatchEvent(new CustomEvent("pilih-tab", { detail: tab }));
    }
  });

  // Tombol [data-salin="id"] menyalin teks elemen itu ke clipboard
  document.addEventListener("click", async function (e) {
    const tombol = e.target.closest("[data-salin]");
    if (!tombol) return;
    const sumber = document.getElementById(tombol.dataset.salin);
    if (!sumber) return;
    try {
      await navigator.clipboard.writeText(sumber.textContent.trim());
      const ikon = tombol.querySelector(".ti");
      if (ikon) {
        ikon.classList.replace("ti-copy", "ti-check");
        setTimeout(function () { ikon.classList.replace("ti-check", "ti-copy"); }, 1500);
      }
      tombol.setAttribute("aria-label", "Tersalin");
    } catch (err) { /* clipboard tidak tersedia: pengguna bisa menyalin manual */ }
  });

  // <form data-konfirmasi="Hapus ...?"> meminta konfirmasi sebelum dikirim
  document.addEventListener("submit", function (e) {
    const pesan = e.target.dataset && e.target.dataset.konfirmasi;
    if (pesan && !window.confirm(pesan)) e.preventDefault();
  });
})();
