// Insight: tren tidur dan stres, donut pemicu stres, dan grafik Sweet Spot tidur.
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

  // ---------- Komposisi minggu: batang bertumpuk per kategori (warna dari kotak legenda = CSS) ----------
  function gambarKomposisi() {
    const kanvas = document.getElementById("grafik-komposisi");
    const data = bacaJSON("data-komposisi");
    if (!kanvas || !data || !adaChart) return;
    const warna = (kat) => {
      const el = document.querySelector(`[data-seri="${kat}"]`);
      return el ? getComputedStyle(el).backgroundColor : token("--teks-pendukung");
    };
    if (grafik.komposisi) grafik.komposisi.destroy();
    grafik.komposisi = new Chart(kanvas, {
      type: "bar",
      data: {
        labels: data.label,
        datasets: data.seri.map((s) => ({
          label: s.nama, data: s.data, backgroundColor: warna(s.kategori),
          borderColor: token("--kartu"), borderWidth: { top: 2 }, borderSkipped: false, maxBarThickness: 56,
        })),
      },
      options: {
        maintainAspectRatio: false,
        animation: tanpaGerak ? false : { duration: 500 },
        scales: {
          x: { stacked: true, grid: { display: false }, ticks: { color: token("--teks-pendukung") } },
          y: { stacked: true, beginAtZero: true, grid: { color: token("--garis") },
               ticks: { color: token("--teks-pendukung"), callback: (v) => `${v} jam` } },
        },
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: (c) => ` ${c.dataset.label}: ${angka(c.parsed.y)} jam` } },
        },
      },
    });
  }
  gambarKomposisi();

  // ---------- Sweet Spot ----------
  const sweet = bacaJSON("data-sweet");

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
    const data = sweet.tidur;
    const teks = token("--teks-pendukung"), garis = token("--garis");
    const aksen = token("--aksen"), sukses = token("--sukses");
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
          pitaZona: { zona: data.ada ? data.zona : null, warna: transparan(sukses, 0.18) },
          tooltip: { callbacks: { label: (c) => ` ${angka(c.parsed.x)} jam, stres ${angka(c.parsed.y)}` } },
        },
        scales: {
          x: { type: "linear", grid: { display: false }, border: { color: garis },
               title: { display: true, text: "Tidur (jam)", color: teks },
               ticks: { color: teks, font: { family: "Plus Jakarta Sans" } } },
          y: { min: 1, max: 10, grid: { color: garis }, border: { display: false },
               title: { display: true, text: "Stres", color: teks },
               ticks: { color: teks, stepSize: 3, font: { family: "Plus Jakarta Sans" } } },
        },
      },
      plugins: [pitaZona],
    });
  }

  // ---------- Tren tidur dan stres ----------
  const kanvasTren = document.getElementById("grafik-tren");
  let tren = bacaJSON("data-tren");

  function gambarTren() {
    if (!kanvasTren || !adaChart || !tren) return;
    const teks = token("--teks-pendukung"), garis = token("--garis");
    // Tidur (0-12 jam, sumbu kiri) dan stres (1-10, sumbu kanan) punya skala sendiri supaya jujur
    const seri = (label, data, nama, sumbu) => ({ label, data, yAxisID: sumbu, borderColor: token(nama),
      backgroundColor: token(nama), tension: 0.35, spanGaps: true, pointRadius: 0, pointHoverRadius: 4,
      pointHitRadius: 12, borderWidth: 2 });
    if (grafik.tren) grafik.tren.destroy();
    grafik.tren = new Chart(kanvasTren, {
      type: "line",
      data: {
        labels: tren.tanggal.map((iso) => { const t = new Date(iso + "T00:00:00"); return `${t.getDate()}/${t.getMonth() + 1}`; }),
        datasets: [seri("Tidur (jam)", tren.tidur, "--aksen", "tidur"), seri("Stres (1-10)", tren.stres, "--peringatan", "stres")],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: tanpaGerak ? false : { duration: 400 },
        interaction: { mode: "index", intersect: false },
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: (c) => `${c.dataset.label}: ${c.parsed.y === null ? "-" : angka(c.parsed.y)}` } },
        },
        scales: {
          x: { grid: { display: false }, border: { color: garis }, ticks: { color: teks, maxTicksLimit: 8, font: { family: "Plus Jakarta Sans" } } },
          tidur: { position: "left", min: 0, max: 12, grid: { color: garis }, border: { display: false },
                   title: { display: true, text: "Tidur (jam)", color: teks },
                   ticks: { color: teks, stepSize: 2, font: { family: "Plus Jakarta Sans" } } },
          stres: { position: "right", min: 1, max: 10, grid: { display: false }, border: { display: false },
                   title: { display: true, text: "Stres", color: teks },
                   ticks: { color: teks, stepSize: 3, font: { family: "Plus Jakarta Sans" } } },
        },
      },
    });
  }

  document.querySelectorAll("[data-rentang]").forEach((tombol) => {
    tombol.addEventListener("click", async () => {
      document.querySelectorAll("[data-rentang]").forEach((t) => t.setAttribute("aria-pressed", String(t === tombol)));
      try {
        const r = await fetch(`${kanvasTren.dataset.url}?range=${tombol.dataset.rentang}`);
        tren = (await r.json()).tren;
        gambarTren();
      } catch (e) { /* grafik lama tetap tampil */ }
    });
  });

  function gambarSemua() { gambarTren(); gambarPemicu(); gambarSweet(); }
  gambarSemua();
})();
