// Beranda: rincian singkat hari prakiraan, checklist sesi hari ini, dan check-in hibrida.
(function () {
  "use strict";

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

  // ===================== Prakiraan =====================
  const dataEl = document.getElementById("data-prakiraan");
  let prakiraan = dataEl ? JSON.parse(dataEl.textContent) : null;
  let dipilih = 0;
  const deret = document.getElementById("deret-cuaca");
  const detail = document.getElementById("detail-hari");

  // Hanya hal yang menambah beban hari itu, sebagai label pendek
  function penyebab(h) {
    const k = h.komponen, hasil = [];
    if (k.jam_kuliah) hasil.push(`Kuliah ${angka(k.jam_kuliah)} jam`);
    if (k.kuliah_pagi) hasil.push(`Kuliah pagi ${h.jam_pertama || ""}`.trim());
    if (k.jam_persiapan) hasil.push(`Persiapan ${angka(k.jam_persiapan)} jam`);
    (h.agenda || []).forEach((judul) => hasil.push(judul));
    if (k.tekanan && h.deadline) hasil.push(h.deadline);
    return hasil;
  }

  function tampilkanDetail(i) {
    if (!prakiraan || !detail) return;
    dipilih = i;
    const h = prakiraan.hari[i];
    const tgl = new Date(h.tanggal + "T00:00:00");
    detail.replaceChildren();

    const judul = buat("p", "rincian-judul cuaca-" + h.cuaca_kunci);
    judul.appendChild(ikonCuaca(h.cuaca_kunci));
    judul.appendChild(buat("strong", "", `${h.hari}, ${tgl.getDate()} ${NAMA_BULAN[tgl.getMonth()]}`));
    judul.appendChild(buat("span", "", `${h.cuaca_nama} ${skorTeks(h.skor)}/10`));
    detail.appendChild(judul);

    const daftar = penyebab(h);
    if (daftar.length) {
      const chip = buat("ul", "chip-penyebab");
      daftar.forEach((teks) => chip.appendChild(buat("li", "", teks)));
      detail.appendChild(chip);
    } else {
      detail.appendChild(buat("p", "catatan-kecil", "Hari longgar: tidak ada kuliah, persiapan, atau deadline dekat."));
    }
    if (h.stres !== null && h.stres !== undefined) {
      let teks = `Dari polamu, hari seperti ini biasanya stres ${Math.round(h.stres)}/10.`;
      if (h.stres_whatif !== null) teks += ` Kalau tidurmu 8 jam, sekitar ${angka(h.stres_whatif)}.`;
      detail.appendChild(buat("p", "catatan-kecil", teks));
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

  // ===================== Simpan dan segarkan =====================
  async function kirim(url, badan, metode = "POST") {
    const r = await fetch(url, { method: metode, headers: { "Content-Type": "application/json" }, body: JSON.stringify(badan) });
    const data = await r.json();
    if (!r.ok) throw new Error(data.error || "Ada yang salah, coba lagi ya.");
    return data;
  }
  const pesanGagal = (e) => (e instanceof TypeError ? "Gagal menghubungi server. Coba lagi ya." : e.message);

  // Bilah check-in, peringatan, dan daftar "Hari ini" diambil ulang dari halaman yang dirender server
  async function segarkan(prakiraanBaru) {
    const r = await fetch(location.href);
    const dokumen = new DOMParser().parseFromString(await r.text(), "text/html");
    ["bilah-checkin", "peringatan-beranda", "agenda-hari-ini"].forEach((id) => {
      const baru = dokumen.getElementById(id);
      if (r.ok && baru) document.getElementById(id).replaceWith(baru);
    });
    if (deret && prakiraanBaru) { prakiraan = prakiraanBaru; perbaruiDeret(); }
  }

  // Centang sesi persiapan langsung tersimpan
  const pesanSesi = document.getElementById("pesan-sesi");
  document.addEventListener("click", async (e) => {
    const tombol = e.target.closest("#agenda-hari-ini [data-centang]");
    if (!tombol) return;
    const sudah = tombol.getAttribute("aria-pressed") === "true";
    const url = document.getElementById("agenda-hari-ini").dataset.urlSesi.replace(/\/0$/, "/" + tombol.dataset.centang);
    tombol.disabled = true;
    pesanSesi.hidden = false;
    try {
      const data = await kirim(url, { selesai: !sudah }, "PATCH");
      pesanSesi.textContent = `${sudah ? "Centang dibatalkan." : "Sesi selesai."} Progres sekarang ${data.progres}%.`;
      window.tampilkanToast(data.pemberitahuan);
      await segarkan(await (await fetch(document.getElementById("tautan-prakiraan").dataset.url)).json());
    } catch (err) {
      pesanSesi.textContent = pesanGagal(err);
      tombol.disabled = false;
    }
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
            await segarkan(data.prakiraan);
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
    katakan("Sebentar ya...");
    try {
      const data = await kirim(form.dataset.url, { tidur, stres, cerita });
      // Dialog masih terbuka (toast tertutup latarnya), jadi pemberitahuannya ikut ditulis di balasan
      katakan([data.balasan, data.pemberitahuan].filter(Boolean).join(" "));
      window.tampilkanToast(data.pemberitahuan);
      tampilkanKonfirmasi(data.konfirmasi);
      input.value = "";
      tidur = stres = null;
      geserTidur.value = 7;
      nilaiTidur.textContent = "belum diisi";
      form.querySelectorAll("[data-stres]").forEach((x) => x.setAttribute("aria-pressed", "false"));
      await segarkan(data.prakiraan);
    } catch (err) {
      katakan(pesanGagal(err));
    } finally {
      tombol.disabled = false;
    }
  });
})();
