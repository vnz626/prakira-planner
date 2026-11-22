// Dashboard: tombol "Kalau aku tidur 8 jam?" dan simulator what-if regresi.
(function () {
  "use strict";

  // ---------- What-if prakiraan ----------
  const tombol = document.getElementById("tombol-whatif-tidur");
  const tabel = document.getElementById("tabel-prakiraan");
  if (tombol && tabel) {
    const baris = Array.from(tabel.tBodies[0].rows);
    const skorAsli = baris.map(function (tr) { return tr.cells[2].textContent; });
    const cuacaAsli = baris.map(function (tr) { return tr.cells[1].textContent; });
    let aktif = false;
    const status = document.getElementById("status-whatif");

    tombol.addEventListener("click", async function () {
      if (aktif) {
        // Kembali ke prakiraan dengan kebiasaan sekarang
        baris.forEach(function (tr, i) {
          tr.cells[2].textContent = skorAsli[i];
          tr.cells[1].textContent = cuacaAsli[i];
        });
        tombol.textContent = "Kalau aku tidur " + tombol.dataset.tidur + " jam?";
        status.textContent = "";
        aktif = false;
        return;
      }
      tombol.disabled = true;
      try {
        const respons = await fetch(tombol.dataset.url + "?tidur=" + tombol.dataset.tidur);
        const data = await respons.json();
        if (!respons.ok || !data.cukup) {
          status.textContent = data.error || data.pesan || "Gagal menghitung ulang.";
          return;
        }
        data.hari.forEach(function (h, i) {
          baris[i].cells[2].textContent = h.skor + " (sebelumnya " + skorAsli[i] + ")";
          baris[i].cells[1].textContent = h.cuaca_ikon + " " + h.cuaca_nama;
        });
        tombol.textContent = "Kembali ke kebiasaan sekarang";
        status.textContent = "Prakiraan dihitung ulang dengan tidur " + tombol.dataset.tidur + " jam.";
        aktif = true;
      } catch (e) {
        status.textContent = "Gagal menghubungi server.";
      } finally {
        tombol.disabled = false;
      }
    });
  }

  // ---------- Simulator regresi ----------
  const form = document.getElementById("form-simulator");
  const hasil = document.getElementById("hasil-simulator");
  if (form && hasil) {
    let timer = null;

    async function hitung() {
      const params = new URLSearchParams(new FormData(form));
      try {
        const respons = await fetch(form.dataset.url + "?" + params.toString());
        const data = await respons.json();
        hasil.textContent = respons.ok && data.cukup ? String(data.prediksi_stres).replace(".", ",") + " / 10" : (data.error || data.pesan);
      } catch (e) {
        hasil.textContent = "Gagal menghubungi server.";
      }
    }

    form.addEventListener("input", function (event) {
      const output = event.target.nextElementSibling;
      if (output && output.tagName === "OUTPUT") output.textContent = event.target.value;
      clearTimeout(timer);
      timer = setTimeout(hitung, 200); // tunggu slider berhenti sebentar
    });
    hitung();
  }
})();
