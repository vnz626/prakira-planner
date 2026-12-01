// Profil: angka jam aktif dan pratinjau label beban untuk hari kuliah biasa (7 jam).
(function () {
  "use strict";

  const geser = document.getElementById("isian-jam-aktif");
  if (!geser) return;
  const keluaran = document.getElementById("nilai-jam-aktif");
  const pratinjau = document.getElementById("pratinjau-jam-aktif");
  const batas = JSON.parse(geser.dataset.batas); // [[40, "longgar", "Longgar"], ...] sama dengan services/beban.py
  const CONTOH_JAM = 7;
  const angka = (x) => String(x).replace(".", ",");

  function perbarui() {
    const jam = Number(geser.value);
    const persen = Math.floor((CONTOH_JAM / jam) * 100 + 0.5);
    const level = batas.find(([b]) => persen <= b) || [100, "penuh", "Penuh"];
    keluaran.textContent = angka(jam);
    pratinjau.className = `pratinjau-jam-aktif level-${level[1]}`;
    pratinjau.innerHTML = "";
    pratinjau.append(`Hari kuliah biasa (${CONTOH_JAM} jam) akan tampil sebagai `);
    const b = document.createElement("b");
    b.textContent = `${level[2]} (${persen}%)`;
    pratinjau.append(b, ".");
  }
  geser.addEventListener("input", perbarui);
  perbarui();
})();
