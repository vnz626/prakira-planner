// Insight: donut pemicu stres, grafik Sweet Spot (titik + kurva + pita zona terbaik),
// dan simulator what-if regresi.
(function () {
  "use strict";

  const angka = (x) => String(Math.round(x * 10) / 10).replace(".", ",");
  const token = (nama) => getComputedStyle(document.documentElement).getPropertyValue(nama).trim();
  // Warna token (#RRGGBB) dengan transparansi, untuk canvas
  function transparan(hex, alfa) {
    const h = hex.replace("#", "");
    const [r, g, b] = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
    return `rgba(${r}, ${g}, ${b}, ${alfa})`;
  }
  const adaChart = typeof Chart !== "undefined";
  const tanpaGerak = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const grafik = {};

  function bacaJSON(id) {
    const el = document.getElementById(id);
    return el ? JSON.parse(el.textContent) : null;
  }

  // ---------- Donut pemicu: warna diambil dari titik legenda (sumber warna = CSS) ----------
  function gambarPemicu() {
    const kanvas = document.getElementById("grafik-pemicu");
    if (!kanvas || !adaChart) return;
    const item = Array.from(document.querySelectorAll("#daftar-pemicu li"));
    if (grafik.pemicu) grafik.pemicu.destroy();
    grafik.pemicu = new Chart(kanvas, {
      type: "doughnut",
      data: {
        labels: item.map((li) => li.querySelector(".nama-pemicu").textContent),
        datasets: [{
          data: item.map((li) => Number(li.dataset.porsi)),
          backgroundColor: item.map((li) => getComputedStyle(li.querySelector(".titik-warna")).backgroundColor),
          borderColor: token("--kartu"),
          borderWidth: 3,
          hoverOffset: 4,
        }],
      },
      options: {
        cutout: "68%",
        animation: tanpaGerak ? false : { duration: 500 },
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: (c) => ` ${c.label}: ${angka(c.parsed)}%` } },
        },
      },
    });
  }

  // ---------- Sweet Spot ----------
  const sweet = bacaJSON("data-sweet");
  let kolomSweet = "tidur";

  // Plugin kecil: pita hijau "zona terbaikmu" di belakang titik dan kurva
  const pitaZona = {
    id: "pitaZona",
    beforeDatasetsDraw(chart, args, opsi) {
      if (!opsi || !opsi.zona) return;
      const { ctx, chartArea, scales } = chart;
      const kiri = scales.x.getPixelForValue(opsi.zona[0]);
      const kanan = scales.x.getPixelForValue(opsi.zona[1]);
      ctx.save();
      ctx.fillStyle = opsi.warna;
      ctx.fillRect(kiri, chartArea.top, Math.max(2, kanan - kiri), chartArea.bottom - chartArea.top);
      ctx.restore();
    },
  };

  function gambarSweet() {
    const kanvas = document.getElementById("grafik-sweet");
    if (!kanvas || !adaChart || !sweet) return;
    const data = sweet[kolomSweet];
    const satuan = kolomSweet === "tidur" ? "jam" : "menit";
    const teks = token("--teks-pendukung"), garis = token("--garis");
    const aksen = token("--aksen"), tenang = token("--tenang");
    if (grafik.sweet) grafik.sweet.destroy();
    grafik.sweet = new Chart(kanvas, {
      type: "scatter",
      data: {
        datasets: [
          { label: "Catatanmu", data: data.titik, pointRadius: 4, pointHoverRadius: 6,
            backgroundColor: transparan(aksen, 0.4), borderColor: "transparent" },
          { label: "Kurva stres", type: "line", data: data.kurva, borderColor: aksen, borderWidth: 2.5,
            pointRadius: 0, tension: 0.4 },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: tanpaGerak ? false : { duration: 400 },
        plugins: {
          legend: { display: false },
          pitaZona: { zona: data.ada ? data.zona : null, warna: transparan(tenang, 0.18) },
          tooltip: { callbacks: { label: (c) => ` ${angka(c.parsed.x)} ${satuan}, stres ${angka(c.parsed.y)}` } },
        },
        scales: {
          x: { type: "linear", grid: { display: false }, border: { color: garis },
               title: { display: true, text: kolomSweet === "tidur" ? "Tidur (jam)" : "Olahraga (menit)", color: teks },
               ticks: { color: teks, font: { family: "Plus Jakarta Sans" } } },
          y: { min: 1, max: 10, grid: { color: garis }, border: { display: false },
               title: { display: true, text: "Stres", color: teks },
               ticks: { color: teks, stepSize: 3, font: { family: "Plus Jakarta Sans" } } },
        },
      },
      plugins: [pitaZona],
    });
  }

  document.querySelectorAll("[data-sweet]").forEach((tombol) => {
    tombol.addEventListener("click", () => {
      kolomSweet = tombol.dataset.sweet;
      document.querySelectorAll("[data-sweet]").forEach((t) => t.setAttribute("aria-pressed", String(t === tombol)));
      gambarSweet();
    });
  });

  function gambarSemua() { gambarPemicu(); gambarSweet(); }
  gambarSemua();
  // Warna grafik ikut berganti saat tema berubah
  new MutationObserver(gambarSemua).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", gambarSemua);

  // ---------- Simulator what-if ----------
  const form = document.getElementById("form-simulator");
  const hasil = document.getElementById("hasil-simulator");
  if (form && hasil) {
    let timer = null;
    async function hitung() {
      const params = new URLSearchParams(new FormData(form));
      try {
        const respons = await fetch(form.dataset.url + "?" + params.toString());
        const data = await respons.json();
        hasil.textContent = respons.ok && data.cukup ? angka(data.prediksi_stres) : "–";
      } catch (e) {
        hasil.textContent = "–";
      }
    }
    form.addEventListener("input", (event) => {
      const output = event.target.closest("label").querySelector("output");
      if (output) output.textContent = String(event.target.value).replace(".", ",");
      clearTimeout(timer);
      timer = setTimeout(hitung, 200); // tunggu slider berhenti sebentar
    });
    hitung();
  }
})();
