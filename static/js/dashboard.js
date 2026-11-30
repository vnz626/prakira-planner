// Beranda: rincian hari prakiraan beban, check-in, dan grafik tren.
(function () {
  "use strict";

  // Komponen skor beban (services/beban.py) dan cara menampilkan nilainya
  const KOMPONEN = {
    jam_kuliah: ["Kuliah", (v) => `${angka(v)} jam`],
    jam_persiapan: ["Persiapan", (v) => `${angka(v)} jam`],
    kuliah_pagi: ["Kuliah pagi", (v) => (v ? "ada" : "tidak")],
    agenda_kelas: ["Agenda di kelas", (v) => (v ? `bobot ${angka(v)}` : "tidak ada")],
    tekanan: ["Tekanan deadline", (v) => angka(v)],
  };
  const NAMA_BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli",
    "Agustus", "September", "Oktober", "November", "Desember"];

  function angka(x) { return String(Math.round(x * 10) / 10).replace(".", ","); }
  const skorTeks = (x) => Number(x).toFixed(1).replace(".", ","); // skor cuaca selalu 1 desimal
  function buat(tag, kelas, teks) {
    const el = document.createElement(tag);
    if (kelas) el.className = kelas;
    if (teks !== undefined) el.textContent = teks;
    return el;
  }
  // Salinan ikon cuaca garis dari <template id="ikon-cuaca-..."> (digambar sekali oleh server)
  function ikonCuaca(kunci) {
    const t = document.getElementById("ikon-cuaca-" + kunci);
    return t ? t.content.firstElementChild.cloneNode(true) : document.createTextNode("");
  }
  function bacaJSON(id) {
    const el = document.getElementById(id);
    return el ? JSON.parse(el.textContent) : null;
  }

  // ===================== Prakiraan =====================
  let prakiraan = bacaJSON("data-prakiraan");
  let dipilih = 0;
  const deret = document.getElementById("deret-cuaca");
  const detail = document.getElementById("detail-hari");

  function tampilkanDetail(i) {
    if (!prakiraan || !detail) return;
    dipilih = i;
    const h = prakiraan.hari[i];
    const tgl = new Date(h.tanggal + "T00:00:00");
    detail.replaceChildren();

    detail.appendChild(buat("h3", "", `${h.hari}, ${tgl.getDate()} ${NAMA_BULAN[tgl.getMonth()]}`));
    const ringkas = buat("p", "ringkas-detail cuaca-" + h.cuaca_kunci);
    ringkas.appendChild(ikonCuaca(h.cuaca_kunci));
    ringkas.appendChild(buat("span", "", `${h.cuaca_nama}, skor beban ${skorTeks(h.skor)} dari 10. ${h.alasan[0].toUpperCase()}${h.alasan.slice(1)}.`));
    detail.appendChild(ringkas);

    // Batang sumbangan: berapa poin tiap komponen menambah skor hari itu
    const maks = Math.max(1, ...Object.values(h.sumbangan));
    const daftar = buat("ul", "daftar-faktor");
    Object.entries(KOMPONEN).forEach(([kunci, [nama, format]]) => {
      const poin = h.sumbangan[kunci] || 0;
      const li = buat("li", "faktor " + (poin > 0 ? "faktor-naik" : ""));
      li.appendChild(buat("span", "", nama));
      const batang = buat("span", "faktor-batang");
      const isi = buat("span", "faktor-isi");
      isi.style.display = "block";
      isi.style.width = (poin / maks * 100).toFixed(0) + "%";
      batang.appendChild(isi);
      li.appendChild(batang);
      li.appendChild(buat("span", "faktor-nilai", poin > 0 ? `${format(h.komponen[kunci])} · +${angka(poin)}` : "–"));
      daftar.appendChild(li);
    });
    detail.appendChild(daftar);
    if (h.deadline) detail.appendChild(buat("p", "catatan-kecil", `Deadline terdekat yang paling menekan: ${h.deadline}.`));

    deret.querySelectorAll(".hari-cuaca").forEach((el, j) => el.setAttribute("aria-pressed", String(j === i)));
  }

  function perbaruiDeret() {
    deret.querySelectorAll(".hari-cuaca").forEach((el, i) => {
      const h = prakiraan.hari[i];
      el.className = "hari-cuaca cuaca-" + h.cuaca_kunci;
      el.querySelector(".hari-ikon").replaceChildren(ikonCuaca(h.cuaca_kunci));
      el.querySelector("[data-skor]").textContent = skorTeks(h.skor);
      el.querySelector("[data-kata]").textContent = h.cuaca_nama;
      el.querySelector("[data-alasan]").textContent = h.alasan;
    });
    tampilkanDetail(dipilih);
  }

  if (deret && prakiraan) {
    deret.addEventListener("click", (e) => {
      const kartu = e.target.closest(".hari-cuaca");
      if (kartu) tampilkanDetail(Number(kartu.dataset.indeks));
    });
    tampilkanDetail(0);
  }

  // ===================== Grafik tren =====================
  const kanvas = document.getElementById("grafik-tren");
  let grafik = null;

  function warna(nama) {
    return getComputedStyle(document.documentElement).getPropertyValue(nama).trim();
  }

  function labelTanggal(iso) {
    const t = new Date(iso + "T00:00:00");
    return `${t.getDate()}/${t.getMonth() + 1}`;
  }

  function gambarGrafik(tren) {
    if (!kanvas || typeof Chart === "undefined") return;
    const teks = warna("--teks-pendukung"), garis = warna("--garis");
    const data = {
      labels: tren.tanggal.map(labelTanggal),
      datasets: [
        { label: "Tidur (jam)", data: tren.tidur, borderColor: warna("--aksen"), backgroundColor: warna("--aksen"),
          tension: 0.35, spanGaps: true, pointRadius: 3, borderWidth: 2 },
        { label: "Stres (1-10)", data: tren.stres, borderColor: warna("--hujan"), backgroundColor: warna("--hujan"),
          tension: 0.35, spanGaps: true, pointRadius: 3, borderWidth: 2 },
      ],
    };
    if (grafik) grafik.destroy();
    grafik = new Chart(kanvas, {
      type: "line",
      data,
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? false : { duration: 400 },
        interaction: { mode: "index", intersect: false },
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: { label: (c) => `${c.dataset.label}: ${c.parsed.y === null ? "-" : angka(c.parsed.y)}` },
          },
        },
        scales: {
          x: { grid: { display: false }, ticks: { color: teks, maxTicksLimit: 8, font: { family: "Plus Jakarta Sans" } },
               border: { color: garis } },
          y: { min: 0, max: 12, grid: { color: garis }, border: { display: false },
               ticks: { color: teks, stepSize: 2, font: { family: "Plus Jakarta Sans" } } },
        },
      },
    });
  }

  let tren = bacaJSON("data-tren");
  let rentang = 7;
  gambarGrafik(tren);

  // Gambar ulang saat tema berganti supaya warna grafik ikut berubah
  new MutationObserver(() => gambarGrafik(tren)).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => gambarGrafik(tren));

  const form = document.getElementById("form-checkin");
  const urlData = form ? form.dataset.urlData : null;

  async function muatData(r) {
    const respons = await fetch(`${urlData}?range=${r}`);
    return respons.json();
  }

  document.querySelectorAll("[data-rentang]").forEach((tombol) => {
    tombol.addEventListener("click", async () => {
      rentang = Number(tombol.dataset.rentang);
      document.querySelectorAll("[data-rentang]").forEach((t) => t.setAttribute("aria-pressed", String(t === tombol)));
      try {
        tren = (await muatData(rentang)).tren;
        gambarGrafik(tren);
      } catch (e) { /* grafik lama tetap tampil */ }
    });
  });

  // ===================== Check-in =====================
  function perbaruiRingkasan(hariIni) {
    document.querySelectorAll("#ringkasan-hari .ringkas").forEach((el) => {
      const kolom = el.dataset.kolom;
      const item = hariIni[kolom];
      const kosong = !hariIni.ada_catatan || item.nilai === null;
      el.className = "ringkas status-" + (item.status || "kosong");
      el.querySelector("[data-nilai]").textContent = kosong ? "–" : angka(item.nilai);
      el.querySelector("[data-satuan]").hidden = kosong;
      const label = el.querySelector("[data-kata]").textContent.split(" · ")[0];
      el.querySelector("[data-kata]").textContent = `${label} · ${kosong ? "belum dicatat" : item.kata}`;
    });
  }

  if (form) {
    const input = document.getElementById("input-checkin");
    const tombol = document.getElementById("tombol-checkin");
    const balasan = document.getElementById("balasan-checkin");

    // Enter = kirim, Shift+Enter = baris baru
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); }
    });

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const cerita = input.value.trim();
      if (!cerita) return;
      tombol.disabled = true;
      balasan.textContent = "Sebentar ya...";
      try {
        const r = await fetch(form.dataset.url, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ cerita }),
        });
        const data = await r.json();
        balasan.textContent = r.ok ? data.balasan : (data.error || "Ada yang salah, coba lagi ya.");
        if (r.ok) {
          input.value = "";
          // Data hari ini mungkin berubah: perbarui ringkasan, grafik, dan prakiraan
          const terbaru = await muatData(rentang);
          perbaruiRingkasan(terbaru.hari_ini);
          tren = terbaru.tren;
          gambarGrafik(tren);
          if (deret) {
            const p = await (await fetch(form.dataset.urlPrakiraan)).json();
            prakiraan = p;
            perbaruiDeret();
          }
        }
      } catch (err) {
        balasan.textContent = "Gagal menghubungi server. Coba lagi ya.";
      } finally {
        tombol.disabled = false;
      }
    });
  }
})();
