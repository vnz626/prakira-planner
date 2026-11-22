// Beranda: rincian hari prakiraan, what-if tidur, check-in ke chatbot, dan grafik tren.
(function () {
  "use strict";

  const NAMA_FAKTOR = {
    tidur_3hari: "Tidur",
    olahraga_3hari: "Olahraga",
    jam_kuliah: "Jam kuliah",
    kuliah_pagi: "Kuliah pagi",
    beban_deadline: "Deadline",
    sentimen_3hari: "Suasana hati",
  };
  const NAMA_BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli",
    "Agustus", "September", "Oktober", "November", "Desember"];

  const angka = (x) => String(Math.round(x * 10) / 10).replace(".", ",");
  const skorTeks = (x) => Number(x).toFixed(1).replace(".", ","); // skor cuaca selalu 1 desimal
  const FAKTOR_UTAMA = 3; // faktor lain disimpan di "Faktor lainnya" supaya kartu tetap ringkas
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
  let skorAwal = null; // skor sebelum what-if, untuk perbandingan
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
    let kalimat = `${h.cuaca_nama}, perkiraan stres ${skorTeks(h.skor)}`;
    if (skorAwal) kalimat += ` (sebelumnya ${skorTeks(skorAwal[i])})`;
    const ringkas = buat("p", "ringkas-detail cuaca-" + h.cuaca_kunci);
    ringkas.appendChild(ikonCuaca(h.cuaca_kunci));
    ringkas.appendChild(buat("span", "", `${kalimat}. Penyebab utama: ${h.alasan}.`));
    detail.appendChild(ringkas);

    // Batang kontribusi: berapa poin tiap faktor menaikkan/menurunkan stres dibanding hari biasa
    const faktor = Object.entries(h.kontribusi).sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]));
    const maks = Math.max(0.5, ...faktor.map(([, v]) => Math.abs(v)));
    const daftar = buat("ul", "daftar-faktor");
    const lainnya = buat("ul", "daftar-faktor");
    faktor.forEach(([nama, nilai], urutan) => {
      const naik = nilai > 0.05, turun = nilai < -0.05;
      const li = buat("li", "faktor " + (naik ? "faktor-naik" : turun ? "faktor-turun" : ""));
      li.appendChild(buat("span", "", NAMA_FAKTOR[nama] || nama));
      const batang = buat("span", "faktor-batang");
      const isi = buat("span", "faktor-isi");
      isi.style.display = "block";
      isi.style.width = (Math.abs(nilai) / maks * 100).toFixed(0) + "%";
      batang.appendChild(isi);
      li.appendChild(batang);
      li.appendChild(buat("span", "faktor-nilai", naik ? `naik ${angka(nilai)}` : turun ? `turun ${angka(-nilai)}` : "biasa"));
      (urutan < FAKTOR_UTAMA ? daftar : lainnya).appendChild(li);
    });
    detail.appendChild(daftar);
    if (lainnya.children.length) {
      const lipat = buat("details", "faktor-lainnya");
      lipat.appendChild(buat("summary", "", "Faktor lainnya"));
      lipat.appendChild(lainnya);
      detail.appendChild(lipat);
    }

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

  // What-if "Kalau aku tidur 8 jam?"
  const tombolWhatif = document.getElementById("tombol-whatif-tidur");
  let prakiraanDasar = prakiraan; // prakiraan dengan kebiasaan sekarang

  function matikanWhatif() {
    prakiraan = prakiraanDasar;
    skorAwal = null;
    if (tombolWhatif) {
      tombolWhatif.textContent = `Kalau aku tidur ${tombolWhatif.dataset.tidur} jam?`;
      tombolWhatif.setAttribute("aria-pressed", "false");
    }
  }

  if (tombolWhatif) {
    tombolWhatif.addEventListener("click", async () => {
      if (skorAwal) { // kembali ke kebiasaan sekarang
        matikanWhatif();
        perbaruiDeret();
        return;
      }
      tombolWhatif.disabled = true;
      try {
        const r = await fetch(`${tombolWhatif.dataset.url}?tidur=${tombolWhatif.dataset.tidur}`);
        const data = await r.json();
        if (!r.ok || !data.cukup) throw new Error(data.error || data.pesan);
        skorAwal = prakiraan.hari.map((h) => h.skor);
        prakiraan = data;
        tombolWhatif.textContent = "Kembali ke kebiasaanku";
        tombolWhatif.setAttribute("aria-pressed", "true");
        perbaruiDeret();
      } catch (err) {
        detail.prepend(buat("p", "", "Prakiraan belum bisa dihitung ulang, coba lagi nanti ya."));
      } finally {
        tombolWhatif.disabled = false;
      }
    });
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
      const pesan = input.value.trim();
      if (!pesan) return;
      tombol.disabled = true;
      balasan.textContent = "Sebentar ya...";
      try {
        const r = await fetch(form.dataset.url, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ pesan }),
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
            if (p.cukup) {
              prakiraanDasar = p;
              matikanWhatif();
              perbaruiDeret();
            }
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
