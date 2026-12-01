// Beranda: kartu utama (hari ini atau besok), minggu ini, checklist sesi, dan check-in hibrida.
// Semua bagian dirender server; setelah data berubah bagian itu diambil ulang dari halaman.
(function () {
  "use strict";

    function angka(x) { return String(Math.round(x * 10) / 10).replace(".", ","); }
  function buat(tag, kelas, teks) {
    const el = document.createElement(tag);
    if (kelas) el.className = kelas;
    if (teks !== undefined) el.textContent = teks;
    return el;
  }

  // ===================== Simpan dan segarkan =====================
  async function kirim(url, badan, metode = "POST") {
    const r = await fetch(url, { method: metode, headers: { "Content-Type": "application/json" }, body: JSON.stringify(badan) });
    const data = await r.json();
    if (!r.ok) throw new Error(data.error || "Ada yang salah, coba lagi ya.");
    return data;
  }
  const pesanGagal = (e) => (e instanceof TypeError ? "Gagal menghubungi server. Coba lagi ya." : e.message);

  function saringBannerBiarkan() {
    document.querySelectorAll(".banner-kurang[data-banner-dl]").forEach((el) => {
      const id = el.dataset.bannerDl;
      const kurang = el.dataset.kurangJam;
      try {
        if (localStorage.getItem(`prakira-abaikan-${id}`) === String(kurang)) el.hidden = true;
      } catch (err) { /* localStorage tidak tersedia */ }
    });
  }
  saringBannerBiarkan();

  // Bagian halaman diambil ulang dari Beranda yang dirender server
  async function segarkan() {
    const r = await fetch(location.href);
    const dokumen = new DOMParser().parseFromString(await r.text(), "text/html");
    ["bilah-checkin", "peringatan-beranda", "kartu-utama", "minggu-ini", "deadline-terdekat"].forEach((id) => {
      const baru = dokumen.getElementById(id);
      const lama = document.getElementById(id);
      if (r.ok && baru && lama) lama.replaceWith(baru);
    });
    saringBannerBiarkan();
  }
  document.addEventListener("prakira:berubah", () => segarkan());

  // Banner "waktu tidak cukup" di Beranda
  document.addEventListener("click", async (e) => {
    const cap = e.target.closest("#peringatan-beranda [data-aksi-kapasitas]");
    const pri = e.target.closest("#peringatan-beranda [data-aksi-prioritas]");
    const biar = e.target.closest("#peringatan-beranda [data-aksi-biarkan]");
    const wadah = document.getElementById("peringatan-beranda");
    if (cap && wadah) {
      try {
        const res = await kirim(wadah.dataset.urlKapasitas, JSON.parse(cap.dataset.aksiKapasitas));
        window.tampilkanToast(res.pesan);
        await segarkan();
      } catch (err) {
        window.tampilkanToast(pesanGagal(err));
      }
    } else if (pri && wadah) {
      try {
        const url = wadah.dataset.urlPrioritas.replace(/\/0(?=\/|$)/, "/" + pri.dataset.aksiPrioritas);
        const res = await kirim(url, { prioritas: true });
        window.tampilkanToast(res.pesan);
        await segarkan();
      } catch (err) {
        window.tampilkanToast(pesanGagal(err));
      }
    } else if (biar) {
      const id = biar.dataset.aksiBiarkan;
      const kurang = biar.dataset.kurang;
      try { localStorage.setItem(`prakira-abaikan-${id}`, String(kurang)); } catch (err) { /* abaikan */ }
      const banner = biar.closest(".banner-kurang");
      if (banner) banner.hidden = true;
    }
  });

  // Centang sesi persiapan membuka dialog Catat sesi
  const pesanSesi = document.getElementById("pesan-sesi");
  document.addEventListener("click", (e) => {
    const tombol = e.target.closest("#agenda-hari-ini [data-centang]");
    if (!tombol || !tombol.dataset.sesi) return;
    window.CatatSesi.buka(JSON.parse(tombol.dataset.sesi), async (data) => {
      if (pesanSesi && data && data.pesan) {
        pesanSesi.textContent = data.pesan;
        pesanSesi.hidden = false;
      }
      await segarkan();
    });
  });

  // ===================== Check-in =====================
  const form = document.getElementById("form-checkin");
  if (!form) return;
  const balasan = document.getElementById("balasan-checkin");
  const katakan = (teks) => { balasan.textContent = teks; balasan.hidden = false; balasan.scrollIntoView({ block: "nearest" }); };

  // Progres yang namanya kurang pasti: tanya dulu, jangan disimpan diam-diam
  const kotakKonfirmasi = document.getElementById("konfirmasi-progres");
  function tampilkanKonfirmasi(daftar) {
    kotakKonfirmasi.replaceChildren();
    daftar.forEach((item) => {
      const kartu = buat("div", "kartu-konfirmasi");
      const jumlah = [item.menit ? `${angka(item.menit / 60)} jam` : "", item.persen !== null ? `${item.persen}%` : ""]
        .filter(Boolean).join(", ");
      kartu.appendChild(buat("p", "", `Progres "${item.sebutan}" (${jumlah}) ini untuk yang mana?`));
      const tombol = buat("div", "aksi-form");
      item.kandidat.forEach((k) => {
        const b = buat("button", "", k.judul);
        b.type = "button";
        b.addEventListener("click", async () => {
          kartu.querySelectorAll("button").forEach((x) => { x.disabled = true; });
          try {
            const data = await kirim(kotakKonfirmasi.dataset.url,
              { deadline_id: k.deadline_id, menit: item.menit, persen: item.persen });
            kartu.remove();
            katakan([data.balasan, data.pemberitahuan].filter(Boolean).join(" "));
            window.tampilkanToast(data.pemberitahuan);
            await segarkan();
          } catch (err) {
            katakan(pesanGagal(err));
            kartu.querySelectorAll("button").forEach((x) => { x.disabled = false; });
          }
        });
        tombol.appendChild(b);
      });
      const batal = buat("button", "tombol-teks", "Bukan, abaikan");
      batal.type = "button";
      batal.addEventListener("click", () => kartu.remove());
      tombol.appendChild(batal);
      kartu.appendChild(tombol);
      kotakKonfirmasi.appendChild(kartu);
    });
  }

  // Kegiatan yang disebut di cerita tapi belum tercatat: tawarkan, jangan dibuat diam-diam
  function tampilkanSaranKegiatan(saran) {
    const lama = document.getElementById("saran-kegiatan");
    if (lama) lama.remove();
    if (!saran || !window.Kegiatan) return;
    const kotak = buat("div", "kartu-konfirmasi saran-kegiatan");
    kotak.id = "saran-kegiatan";
    kotak.appendChild(buat("p", "", saran.teks));
    const aksi = buat("div", "aksi-form");
    const ya = buat("button", "", "Tambah kegiatan");
    ya.type = "button";
    ya.addEventListener("click", () => {
      document.getElementById("dialog-checkin").close();
      window.Kegiatan.buka(saran.isian);
      kotak.remove();
    });
    const tidak = buat("button", "tombol-teks", "Tidak usah");
    tidak.type = "button";
    tidak.addEventListener("click", () => kotak.remove());
    aksi.append(ya, tidak);
    kotak.appendChild(aksi);
    kotakKonfirmasi.after(kotak);
  }

  const input = document.getElementById("input-checkin");
  const tombol = document.getElementById("tombol-checkin");
  const geserTidur = document.getElementById("isian-tidur");
  const nilaiTidur = document.getElementById("nilai-tidur");
  let tidur = null; // hanya dikirim kalau slider disentuh
  let stres = null;

  const isiTidur = () => { tidur = Number(geserTidur.value); nilaiTidur.textContent = `${angka(tidur)} jam`; };
  geserTidur.addEventListener("input", isiTidur);
  geserTidur.addEventListener("change", isiTidur);

  form.querySelectorAll("[data-stres]").forEach((b) => b.addEventListener("click", () => {
    stres = stres === Number(b.dataset.stres) ? null : Number(b.dataset.stres); // klik lagi = batal
    form.querySelectorAll("[data-stres]").forEach((x) =>
      x.setAttribute("aria-pressed", String(Number(x.dataset.stres) === stres)));
  }));

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const cerita = input.value.trim();
    if (!cerita && tidur === null && stres === null) {
      katakan("Isi jam tidur, tingkat stres, atau ceritamu dulu ya.");
      return;
    }
    tombol.disabled = true;
    const teksAsli = tombol.lastChild.textContent;
    tombol.classList.add("memuat");
    tombol.lastChild.textContent = cerita ? "Membaca cerita…" : "Menyimpan…";
    try {
      const data = await kirim(form.dataset.url, { tidur, stres, cerita });
      // Dialog masih terbuka (toast tertutup latarnya), jadi pemberitahuannya ikut ditulis di balasan
      katakan([data.balasan, data.pemberitahuan].filter(Boolean).join(" "));
      window.tampilkanToast(data.pemberitahuan);
      tampilkanKonfirmasi(data.konfirmasi);
      tampilkanSaranKegiatan(data.saran_kegiatan);
      input.value = "";
      tidur = stres = null;
      geserTidur.value = 7;
      nilaiTidur.textContent = "belum diisi";
      form.querySelectorAll("[data-stres]").forEach((x) => x.setAttribute("aria-pressed", "false"));
      await segarkan();
    } catch (err) {
      katakan(pesanGagal(err));
    } finally {
      tombol.disabled = false;
      tombol.classList.remove("memuat");
      tombol.lastChild.textContent = teksAsli;
    }
  });
})();
