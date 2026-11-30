// Dialog "Catat sesi" — dipakai bersama oleh Beranda dan Rencana.
(function () {
  "use strict";

  const BATAS_TOTAL_ESTIMASI = 3;
  const dialog = document.getElementById("dialog-catat-sesi");
  if (!dialog) return;

  const angka = (x) => {
    const r = Math.round(Number(x) * 10) / 10;
    return (Number.isInteger(r) ? String(r) : r.toFixed(1)).replace(".", ",");
  };

  function formatDurasi(menit) {
    const m = Math.round(Number(menit));
    if (m < 60) return `${m} mnt`;
    if (m % 30 === 0) return `${angka(m / 60)} jam`;
    const jam = Math.floor(m / 60);
    const sisa = m % 60;
    return `${jam} jam ${sisa} mnt`;
  }

  function progresOtomatis(estimasiJam, menitTerpakai) {
    if (!estimasiJam || estimasiJam <= 0) return 100;
    return Math.min(100, Math.floor((menitTerpakai / (estimasiJam * 60)) * 100 + 0.5));
  }

  // Mengikuti rumus server di services/estimasi.py:sisa_jam (termasuk batas 3x estimasi awal).
  function hitungSisa(estimasiJam, progres, menitTerpakai) {
    const terpakai = menitTerpakai / 60;
    if (progres >= 100) return { sisa: 0, kenaBatas: false };
    if (terpakai > 0 && progres === progresOtomatis(estimasiJam, menitTerpakai)) {
      return { sisa: Math.round(Math.max(0, estimasiJam - terpakai) * 100) / 100, kenaBatas: false };
    }
    if (progres > 0) {
      if (terpakai > 0) {
        const mentah = terpakai / (progres / 100);
        const batas = estimasiJam * BATAS_TOTAL_ESTIMASI;
        const kenaBatas = mentah > batas;
        const total = Math.min(mentah, batas);
        return { sisa: Math.round(Math.max(0, total - terpakai) * 100) / 100, kenaBatas };
      }
      return { sisa: Math.round((estimasiJam * (100 - progres) / 100) * 100) / 100, kenaBatas: false };
    }
    return { sisa: Math.round(Math.max(0, estimasiJam - terpakai) * 100) / 100, kenaBatas: false };
  }

  const subEl = document.getElementById("sub-catat-sesi");
  const errorEl = document.getElementById("error-catat-sesi");
  const form = document.getElementById("form-catat-sesi");
  const panelDicatat = document.getElementById("panel-sudah-dicatat");
  const pilihanDurasi = document.getElementById("pilihan-durasi");
  const kotakLainnya = document.getElementById("durasi-lainnya");
  const inputJam = document.getElementById("durasi-jam");
  const inputMenit = document.getElementById("durasi-menit");
  const namaDlEl = document.getElementById("nama-dl-catat");
  const geser = document.getElementById("geser-progres");
  const penanda = document.getElementById("penanda-progres");
  const angkaInput = document.getElementById("angka-progres");
  const teksSebelumnya = document.getElementById("teks-sebelumnya");
  const tombol100 = document.getElementById("tombol-beres-100");
  const kotakPratinjau = document.getElementById("pratinjau-sisa-sesi");
  const teksPratinjau = document.getElementById("teks-pratinjau-sisa");
  const teksBatas = document.getElementById("peringatan-batas-sesi");
  const panel100 = document.getElementById("panel-selesai-100");
  const info100 = document.getElementById("info-selesai-100");
  const inputTotalJam = document.getElementById("isian-total-jam");
  const tombolTidakSempat = document.getElementById("tombol-tidak-sempat");
  const tombolSimpan = document.getElementById("tombol-simpan-sesi");
  const ringkasDicatat = document.getElementById("ringkas-dicatat");
  const pesanTidakBisaBatal = document.getElementById("pesan-tidak-bisa-batal");
  const tombolBatalkan = document.getElementById("tombol-batalkan-catatan");

  let aktif = null;
  let onSelesaiCb = null;
  let progresDisentuh = false;

  const urlSesi = (id) => dialog.dataset.url.replace(/\/0(?=\/|$)/, "/" + id);

  function tampilkanError(pesan) {
    errorEl.textContent = pesan || "";
    errorEl.hidden = !pesan;
  }

  function menitDipilih() {
    const radio = form.querySelector('input[name="durasi_catat"]:checked');
    if (!radio) return aktif ? aktif.menit : 60;
    if (radio.value === "lainnya") {
      const j = Math.max(0, Math.min(12, Number(inputJam.value) || 0));
      const m = Math.max(0, Math.min(55, Number(inputMenit.value) || 0));
      return j * 60 + m;
    }
    return Number(radio.value);
  }

  function setProgres(nilai) {
    const min = aktif ? aktif.progres : 0;
    const bersih = Math.max(min, Math.min(100, Math.round(Number(nilai) || 0)));
    geser.value = bersih;
    angkaInput.value = bersih;
    return bersih;
  }

  function buatChipDurasi(durasiRencana) {
    const daftar = Array.from(new Set([30, 60, 90, durasiRencana])).sort((a, b) => a - b);
    pilihanDurasi.replaceChildren();
    daftar.forEach((m) => {
      const label = document.createElement("label");
      label.className = "chip-durasi";
      const input = document.createElement("input");
      input.type = "radio";
      input.name = "durasi_catat";
      input.value = String(m);
      input.checked = m === durasiRencana;
      const span = document.createElement("span");
      span.textContent = m === durasiRencana ? `${formatDurasi(m)} · sesuai rencana` : formatDurasi(m);
      label.append(input, span);
      pilihanDurasi.appendChild(label);
    });
    const labelLain = document.createElement("label");
    labelLain.className = "chip-durasi";
    const inputLain = document.createElement("input");
    inputLain.type = "radio";
    inputLain.name = "durasi_catat";
    inputLain.value = "lainnya";
    const spanLain = document.createElement("span");
    spanLain.textContent = "Lainnya…";
    labelLain.append(inputLain, spanLain);
    pilihanDurasi.appendChild(labelLain);
  }

  function perbaruiPratinjau() {
    if (!aktif) return;
    const menit = menitDipilih();
    if (!progresDisentuh) {
      const auto = progresOtomatis(aktif.estimasi_jam, aktif.menit_terpakai + menit);
      setProgres(auto);
    }
    const persen = Number(angkaInput.value);
    const selesai100 = persen >= 100;

    kotakPratinjau.hidden = selesai100;
    panel100.hidden = !selesai100;
    tombolSimpan.textContent = selesai100 ? "Simpan dan tandai selesai" : "Simpan";

    if (selesai100) {
      const jamBerikut = aktif.menit_berikutnya / 60;
      info100.textContent = aktif.jumlah_berikutnya
        ? `${aktif.judul} akan ditandai selesai. ${aktif.jumlah_berikutnya} sesi berikutnya (${angka(jamBerikut)} jam) dihapus dari rencana.`
        : `${aktif.judul} akan ditandai selesai.`;
      if (!inputTotalJam.dataset.diubah) {
        const saranTotal = Math.max(0.5, Math.round(((aktif.menit_terpakai + menit) / 60) * 2) / 2);
        inputTotalJam.value = saranTotal;
      }
      return;
    }

    const totalMenit = aktif.menit_terpakai + menit;
    const { sisa, kenaBatas } = hitungSisa(aktif.estimasi_jam, persen, totalMenit);
    const terjadwalJam = aktif.menit_berikutnya / 60;
    let teks = `Perkiraan sisa: ±${angka(sisa)} jam lagi.`;
    if (aktif.jumlah_berikutnya > 0) {
      const bedaMenit = Math.round((sisa - terjadwalJam) * 60);
      if (bedaMenit <= -30) {
        teks += " Rencana akan dirapikan, sebagian sesi berikutnya dipersingkat atau dihapus.";
      } else if (bedaMenit >= 30) {
        teks = `Perkiraan sisa: ±${angka(sisa)} jam lagi, lebih banyak dari yang terjadwal (${angka(terjadwalJam)} jam). Rencana akan ditambah.`;
      } else {
        teks += ` Sudah terjadwal ${angka(terjadwalJam)} jam di ${aktif.jumlah_berikutnya} sesi berikutnya.`;
      }
    }
    teksPratinjau.textContent = teks;
    if (kenaBatas) {
      teksBatas.textContent = `Progresnya lebih lambat dari perkiraan. Sisa dihitung maksimal ±${angka(sisa)} jam; ubah perkiraan waktu di deadline kalau perlu.`;
      teksBatas.hidden = false;
    } else {
      teksBatas.hidden = true;
    }
  }

  async function kirim(badan) {
    tampilkanError("");
    const tombol = [tombolSimpan, tombolTidakSempat, tombolBatalkan];
    tombol.forEach((b) => { b.disabled = true; });
    try {
      const r = await fetch(urlSesi(aktif.id), {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(badan),
      });
      const data = await r.json();
      if (!r.ok) throw new Error(data.error || "Perubahan gagal disimpan.");
      dialog.close();
      if (onSelesaiCb) await onSelesaiCb(data);
      if (data.pesan) window.tampilkanToast(data.pesan);
    } catch (e) {
      tampilkanError(e instanceof TypeError ? "Gagal menghubungi server. Coba lagi ya." : e.message);
    } finally {
      tombol.forEach((b) => { b.disabled = false; });
    }
  }

  pilihanDurasi.addEventListener("change", () => {
    const radio = form.querySelector('input[name="durasi_catat"]:checked');
    const lainnya = radio && radio.value === "lainnya";
    kotakLainnya.hidden = !lainnya;
    if (lainnya) {
      inputJam.value = Math.floor(aktif.menit / 60);
      inputMenit.value = aktif.menit % 60;
    }
    perbaruiPratinjau();
  });

  [inputJam, inputMenit].forEach((el) => el.addEventListener("input", perbaruiPratinjau));

  geser.addEventListener("input", () => {
    progresDisentuh = true;
    setProgres(geser.value);
    perbaruiPratinjau();
  });

  angkaInput.addEventListener("input", () => {
    progresDisentuh = true;
    if (angkaInput.value === "") return;
    const v = Number(angkaInput.value);
    if (v >= aktif.progres && v <= 100) {
      geser.value = v;
      perbaruiPratinjau();
    }
  });
  angkaInput.addEventListener("change", () => {
    progresDisentuh = true;
    setProgres(angkaInput.value);
    perbaruiPratinjau();
  });

  tombol100.addEventListener("click", () => {
    progresDisentuh = true;
    setProgres(100);
    perbaruiPratinjau();
  });

  inputTotalJam.addEventListener("input", () => { inputTotalJam.dataset.diubah = "1"; });

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const menit = menitDipilih();
    if (menit < 5 || menit > 720) {
      tampilkanError("Lama pengerjaan harus antara 5 menit dan 12 jam.");
      return;
    }
    const persen = setProgres(angkaInput.value);
    const badan = {
      menit,
      persen: progresDisentuh ? persen : null,
    };
    if (persen === 100 && inputTotalJam.value.trim() !== "") {
      badan.jam_nyata = Number(inputTotalJam.value);
    }
    kirim({ catat: badan });
  });

  tombolTidakSempat.addEventListener("click", () => kirim({ tidak_sempat: true }));
  tombolBatalkan.addEventListener("click", () => kirim({ batalkan_catatan: true }));

  function buka(data, onSelesai) {
    aktif = data;
    onSelesaiCb = onSelesai || null;
    progresDisentuh = false;
    tampilkanError("");
    subEl.textContent = `${data.label} · ${data.waktu_teks || data.sub}`;

    if (data.selesai) {
      form.hidden = true;
      panelDicatat.hidden = false;
      const durasiTeks = formatDurasi(data.menit_realisasi || data.menit);
      const sebelum = data.progres_sebelum !== null && data.progres_sebelum !== undefined ? data.progres_sebelum : 0;
      const sesudah = data.progres_sesudah !== null && data.progres_sesudah !== undefined ? data.progres_sesudah : data.progres;
      ringkasDicatat.textContent = data.menyelesaikan
        ? `${durasiTeks} · selesai 100%`
        : `${durasiTeks} · progres ${sebelum}% → ${sesudah}%`;
      tombolBatalkan.hidden = !data.bisa_batal;
      pesanTidakBisaBatal.hidden = Boolean(data.bisa_batal);
    } else {
      form.hidden = false;
      panelDicatat.hidden = true;
      kotakLainnya.hidden = true;
      delete inputTotalJam.dataset.diubah;
      inputTotalJam.value = "";
      namaDlEl.textContent = data.judul;
      teksSebelumnya.textContent = `(sebelumnya ${data.progres}%)`;
      angkaInput.min = data.progres;
      penanda.style.left = `calc(8px + (100% - 16px) * ${data.progres / 100})`;
      dialog.className = `lembar dialog-catat dl-${data.warna ?? 0}`;
      buatChipDurasi(data.menit);
      perbaruiPratinjau();
    }

    if (!dialog.open) dialog.showModal();
  }

  window.CatatSesi = { buka, hitungSisa, progresOtomatis, formatDurasi };
})();
