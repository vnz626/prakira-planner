// Insight: simulator what-if regresi (geser tidur, air, olahraga -> /api/prediksi).
(function () {
  "use strict";

  const form = document.getElementById("form-simulator");
  const hasil = document.getElementById("hasil-simulator");
  if (!form || !hasil) return;

  let timer = null;

  async function hitung() {
    const params = new URLSearchParams(new FormData(form));
    try {
      const respons = await fetch(form.dataset.url + "?" + params.toString());
      const data = await respons.json();
      hasil.textContent = respons.ok && data.cukup
        ? String(data.prediksi_stres).replace(".", ",") + " / 10"
        : (data.error || data.pesan);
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
})();
