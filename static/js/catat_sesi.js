// Dialog "Catat sesi" — dipakai bersama oleh Beranda dan Rencana.
(function () {
  "use strict";

  const BATAS_TOTAL = 3.0;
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

  // Mengikuti rumus gabungan di services/estimasi.py:sisa_jam.
  function hitungSisa(estimasiJam, progres, menitTerpakai, cara = "gabungan") {
    if (progres >= 100) return { sisa: 0, sisaEstimasi: 0, kenaBatas: false };
    const E = Number(estimasiJam);
    const T = menitTerpakai / 60;
    const p = progres / 100;
    const sisaEstimasi = E * (1 - p);
    if (cara === "estimasi") {
      return {
        sisa: Math.round(Math.max(0, sisaEstimasi) * 100) / 100,
        sisaEstimasi: Math.round(Math.max(0, sisaEstimasi) * 100) / 100,
        kenaBatas: false,
      };
    }
    if (T > 0 && progres === progresOtomatis(E, menitTerpakai)) {
      const s = Math.round(Math.max(0, E - T) * 100) / 100;
      return { sisa: s, sisaEstimasi: Math.round(Math.max(0, sisaEstimasi) * 100) / 100, kenaBatas: false };
    }
    const sisaKecepatan = p > 0 ? (T / p - T) : sisaEstimasi;
    const w = E > 0 ? Math.min(1, T / E) : 1;
    const gabungan = w * sisaKecepatan + (1 - w) * sisaEstimasi;
    const sisaMaks = Math.max(0, BATAS_TOTAL * E - T);
    const kenaBatas = T > 0 && progres > 0 && T + gabungan > BATAS_TOTAL * E;
    const sisa = Math.round(Math.max(0, Math.min(gabungan, sisaMaks)) * 100) / 100;
    return {
      sisa,
      sisaEstimasi: Math.round(Math.max(0, sisaEstimasi) * 100) / 100,
      kenaBatas,
    };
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
  const penandaTarget = document.getElementById("penanda-target");
  const angkaInput = document.getElementById("angka-progres");
  const teksSebelumnya = document.getElementById("teks-sebelumnya");
  const teksTargetSesi = document.getElementById("teks-target-sesi");
  const tombol100 = document.getElementById("tombol-beres-100");
  const kotakTertinggal = document.getElementById("kotak-tertinggal");
  const judulTertinggal = document.getElementById("judul-tertinggal");
  const ringkasTertinggal = document.getElementById("ringkas-tertinggal");
  const labelCaraEstimasi = document.getElementById("label-cara-estimasi");
  const teksLebihCepat = document.getElementById("teks-lebih-cepat");
  const kotakPratinjau = document.getElementById("pratinjau-sisa-sesi");
  const teksPratinjau = document.getElementById("teks-pratinjau-sisa");
  const teksBatas = document.getElementById("peringatan-batas-sesi");
  const kotakDampak = document.getElementById("kotak-dampak");
  const statusDampak = document.getElementById("status-dampak");
  const isiDampak = document.getElementById("isi-dampak");
  const daftarDampak = document.getElementById("daftar-dampak");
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
  let caraSisa = "gabungan";
  let adaPerubahanRencana = false;
  let timerDampak = null;
  let kontrolDampak = null;

  const urlSesi = (id) => dialog.dataset.url.replace(/\/0(?=\/|$)/, "/" + id);
  const urlPratinjau = (id) => dialog.dataset.urlPratinjau.replace(/\/0(?=\/|$)/, "/" + id);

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

  function perbaruiTombolSimpan(persen) {
    if (persen >= 100) tombolSimpan.textContent = "Simpan dan tandai selesai";
    else if (adaPerubahanRencana) tombolSimpan.textContent = "Simpan dan atur ulang";
    else tombolSimpan.textContent = "Simpan";
  }

  function tampilkanDampak(data) {
    const perubahan = (data && data.perubahan) || [];
    const darurat = (data && data.pakai_darurat) || [];
    const libur = (data && data.pakai_libur) || [];
    adaPerubahanRencana = perubahan.some((p) => p.jenis !== "tetap");

    statusDampak.hidden = true;
    statusDampak.classList.remove("memuat");
    if (!adaPerubahanRencana && !darurat.length && !libur.length) {
      kotakDampak.hidden = true;
      isiDampak.hidden = true;
      perbaruiTombolSimpan(Number(angkaInput.value));
      return;
    }

    daftarDampak.replaceChildren();
    perubahan.forEach((p) => {
      const li = document.createElement("li");
      const titik = document.createElement("i");
      titik.className = `titik-dl dl-${p.deadline_id % 5}`;
      titik.setAttribute("aria-hidden", "true");
      const span = document.createElement("span");
      if (p.jenis === "tambah") {
        const daftarSesi = p.sesi && p.sesi.length ? ` (${p.sesi.join(", ")})` : "";
        span.textContent = `${p.judul}: +${angka(p.menit / 60)} jam${daftarSesi}`;
      } else if (p.jenis === "kurang") {
        span.textContent = `${p.judul}: −${angka(p.menit / 60)} jam`;
      } else if (p.jenis === "hapus") {
        span.textContent = `${p.judul}: sesi berikutnya dihapus`;
      } else if (p.jenis === "pindah") {
        span.textContent = `${p.judul}: ${p.dari} → ${p.ke}`;
      } else {
        span.textContent = `${p.judul}: tetap`;
      }
      li.append(titik, span);
      daftarDampak.appendChild(li);
    });
    darurat.forEach((d) => {
      const li = document.createElement("li");
      const ikon = document.createElement("i");
      ikon.className = "ti ti-bolt";
      ikon.setAttribute("aria-hidden", "true");
      const span = document.createElement("span");
      span.textContent = `${d.hari} memakai ${angka(d.menit / 60)} jam belajar darurat`;
      li.append(ikon, span);
      daftarDampak.appendChild(li);
    });
    libur.forEach((l) => {
      const li = document.createElement("li");
      const ikon = document.createElement("i");
      ikon.className = "ti ti-sun";
      ikon.setAttribute("aria-hidden", "true");
      const span = document.createElement("span");
      span.textContent = `Memakai hari libur ${l.hari}`;
      li.append(ikon, span);
      daftarDampak.appendChild(li);
    });

    isiDampak.hidden = false;
    kotakDampak.hidden = false;
    perbaruiTombolSimpan(Number(angkaInput.value));
  }

  function jadwalkanPratinjauServer() {
    clearTimeout(timerDampak);
    if (kontrolDampak) kontrolDampak.abort();
    if (!aktif || aktif.selesai) return;

    const menit = menitDipilih();
    if (menit < 5 || menit > 720) return;
    const persen = Number(angkaInput.value);

    timerDampak = setTimeout(async () => {
      kontrolDampak = new AbortController();
      const timeoutId = setTimeout(() => kontrolDampak.abort(), 3000);
      kotakDampak.hidden = false;
      isiDampak.hidden = true;
      statusDampak.textContent = "Menghitung dampak…";
      statusDampak.classList.add("memuat");
      statusDampak.hidden = false;

      try {
        const badan = {
          catat: {
            menit,
            persen: progresDisentuh ? persen : null,
            cara_sisa: caraSisa,
          },
        };
        const r = await fetch(urlPratinjau(aktif.id), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(badan),
          signal: kontrolDampak.signal,
        });
        clearTimeout(timeoutId);
        const data = await r.json();
        if (!r.ok) throw new Error(data.error || "Gagal menghitung dampak.");
        tampilkanDampak(data);
      } catch (e) {
        clearTimeout(timeoutId);
        adaPerubahanRencana = false;
        statusDampak.classList.remove("memuat");
        isiDampak.hidden = true;
        statusDampak.textContent = "Dampak belum bisa dihitung, rencana tetap akan diperbarui setelah disimpan.";
        statusDampak.hidden = false;
        kotakDampak.hidden = false;
        perbaruiTombolSimpan(Number(angkaInput.value));
      }
    }, 400);
  }

  function perbaruiPratinjau(mintaDampak = true) {
    if (!aktif) return;
    const menit = menitDipilih();
    if (!progresDisentuh) {
      const auto = progresOtomatis(aktif.estimasi_jam, aktif.menit_terpakai + menit);
      setProgres(auto);
    }
    const persen = Number(angkaInput.value);
    const selesai100 = persen >= 100;
    const target = aktif.target_progres;
    const tertinggal = !selesai100 && target !== null && target !== undefined && persen < target - 10;
    const lebihCepat = !selesai100 && target !== null && target !== undefined && persen > target + 10;

    if (!tertinggal) caraSisa = "gabungan";
    form.querySelectorAll('input[name="cara_sisa"]').forEach((r) => {
      r.checked = r.value === caraSisa;
    });

    kotakPratinjau.hidden = selesai100;
    panel100.hidden = !selesai100;
    teksLebihCepat.hidden = !lebihCepat;

    const totalMenit = aktif.menit_terpakai + menit;
    const { sisa, sisaEstimasi, kenaBatas } = hitungSisa(aktif.estimasi_jam, persen, totalMenit, caraSisa);
    const terjadwalJam = aktif.menit_berikutnya / 60;

    if (tertinggal) {
      kotakTertinggal.hidden = false;
      judulTertinggal.textContent = `Kamu tertinggal dari rencana (target ${target}%, tercatat ${persen}%).`;
      const gabInfo = hitungSisa(aktif.estimasi_jam, persen, totalMenit, "gabungan");
      ringkasTertinggal.textContent = `Perkiraan sisa: ±${angka(gabInfo.sisa)} jam. Yang terjadwal baru ${angka(terjadwalJam)} jam.`;
      labelCaraEstimasi.textContent = `Tetap pakai perkiraan awal (sisa ${angka(sisaEstimasi)} jam)`;
    } else {
      kotakTertinggal.hidden = true;
    }

    if (selesai100) {
      adaPerubahanRencana = false;
      kotakDampak.hidden = true;
      clearTimeout(timerDampak);
      const jamBerikut = aktif.menit_berikutnya / 60;
      info100.textContent = aktif.jumlah_berikutnya
        ? `${aktif.judul} akan ditandai selesai. ${aktif.jumlah_berikutnya} sesi berikutnya (${angka(jamBerikut)} jam) dihapus dari rencana.`
        : `${aktif.judul} akan ditandai selesai.`;
      if (!inputTotalJam.dataset.diubah) {
        const saranTotal = Math.max(0.5, Math.round(((aktif.menit_terpakai + menit) / 60) * 2) / 2);
        inputTotalJam.value = saranTotal;
      }
      perbaruiTombolSimpan(persen);
      return;
    }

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

    perbaruiTombolSimpan(persen);
    if (mintaDampak) jadwalkanPratinjauServer();
  }

  async function kirim(badan) {
    tampilkanError("");
    clearTimeout(timerDampak);
    if (kontrolDampak) kontrolDampak.abort();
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
    perbaruiPratinjau(true);
  });

  [inputJam, inputMenit].forEach((el) => el.addEventListener("input", () => perbaruiPratinjau(true)));

  form.querySelectorAll('input[name="cara_sisa"]').forEach((r) => r.addEventListener("change", () => {
    caraSisa = r.value;
    perbaruiPratinjau(true);
  }));

  geser.addEventListener("input", () => {
    progresDisentuh = true;
    setProgres(geser.value);
    perbaruiPratinjau(true);
  });

  angkaInput.addEventListener("input", () => {
    progresDisentuh = true;
    if (angkaInput.value === "") return;
    const v = Number(angkaInput.value);
    if (v >= aktif.progres && v <= 100) {
      geser.value = v;
      perbaruiPratinjau(true);
    }
  });
  angkaInput.addEventListener("change", () => {
    progresDisentuh = true;
    setProgres(angkaInput.value);
    perbaruiPratinjau(true);
  });

  tombol100.addEventListener("click", () => {
    progresDisentuh = true;
    setProgres(100);
    perbaruiPratinjau(false);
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
      cara_sisa: caraSisa,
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
    caraSisa = "gabungan";
    adaPerubahanRencana = false;
    clearTimeout(timerDampak);
    if (kontrolDampak) kontrolDampak.abort();
    tampilkanError("");
    subEl.textContent = `${data.label} · ${data.waktu_teks || data.sub}`;
    dialog.className = `lembar dialog-catat dl-${data.warna ?? 0}`;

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
      kotakDampak.hidden = true;
      delete inputTotalJam.dataset.diubah;
      inputTotalJam.value = "";
      namaDlEl.textContent = data.judul;
      teksSebelumnya.textContent = `(sebelumnya ${data.progres}%)`;
      angkaInput.min = data.progres;
      penanda.style.left = `calc(8px + (100% - 16px) * ${data.progres / 100})`;
      const hasTarget = data.target_progres !== null && data.target_progres !== undefined;
      penandaTarget.hidden = !hasTarget;
      teksTargetSesi.hidden = !hasTarget;
      if (hasTarget) {
        penandaTarget.style.left = `calc(8px + (100% - 16px) * ${data.target_progres / 100})`;
        teksTargetSesi.textContent = `Target sesi ini: ${data.target_progres}%`;
      }
      buatChipDurasi(data.menit);
      perbaruiPratinjau(true);
    }

    if (!dialog.open) dialog.showModal();
  }

  window.CatatSesi = { buka, hitungSisa, progresOtomatis, formatDurasi };
})();
