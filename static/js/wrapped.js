// Wrapped: unduh kartu rekap sebagai gambar PNG.
// Memakai html-to-image (merender lewat SVG foreignObject) karena mendukung CSS modern
// seperti color-mix(); html2canvas 1.4.1 gagal membaca warna tersebut.
(function () {
  "use strict";

  const tombol = document.getElementById("tombol-unduh");
  const kartu = document.getElementById("kartu-wrapped");
  if (!tombol || !kartu) return;

  tombol.addEventListener("click", async function () {
    if (typeof htmlToImage === "undefined") {
      alert("Fitur unduh belum siap, coba muat ulang halaman ya.");
      return;
    }
    const label = tombol.innerHTML;
    tombol.disabled = true;
    tombol.lastChild.textContent = "Menyiapkan...";
    try {
      await document.fonts.ready; // pastikan font tulisan tangan sudah dimuat
      // Tanpa opsi backgroundColor: opsi itu menimpa warna kertas kartu
      const url = await htmlToImage.toPng(kartu, { pixelRatio: 2 });
      const tautan = document.createElement("a");
      tautan.download = tombol.dataset.namaFile || "sksehat-wrapped.png";
      tautan.href = url;
      tautan.click();
    } catch (e) {
      alert("Gambar gagal dibuat, coba lagi ya.");
    } finally {
      tombol.innerHTML = label;
      tombol.disabled = false;
    }
  });
})();
