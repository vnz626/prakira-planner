// Halaman Rencana: pilih hari, tampilan Minggu/Hari, sorot deadline, dialog deadline/jadwal/sesi,
// geser sesi (drag & drop), dan tandai selesai. Setelah sesi diubah, isi halaman dimuat ulang
// dari server tanpa pindah halaman.
(function () {
  "use strict";

  const tinggiJam = () => Number(document.getElementById("papan").dataset.tinggiJam); // services/rencana.py
  const isi = () => document.getElementById("isi-rencana");
  const keadaan = { hari: Number(isi().dataset.dipilih), tampilan: "minggu", sorot: null, dibuka: new Set(),
    filterDl: "semua", filterKat: "semua" };

  const angka = (x) => String(Math.round(x * 10) / 10).replace(".", ",");
  const urlId = (templat, id) => templat.replace(/\/0(?=\/|$)/, "/" + id);

  // ---------- Keadaan tampilan (dipasang lagi setelah isi dimuat ulang) ----------
  // Kolom hari tanpa kegiatan tampil ringkas; diklik untuk dibuka ke lebar normal
  function aturKolom() {
    const gulung = document.querySelector(".gulung-papan");
    if (!gulung) return;
    const kolom = ["var(--lebar-label-jam)"];
    document.querySelectorAll(".kolom-waktu").forEach((k) => {
      const i = Number(k.dataset.kolom);
      const ringkas = k.classList.contains("ringkas") && !keadaan.dibuka.has(i);
      k.classList.toggle("dibuka", keadaan.dibuka.has(i));
      const kepala = document.querySelector(`[data-pilih-hari="${i}"]`);
      if (kepala) kepala.classList.toggle("dibuka", keadaan.dibuka.has(i));
      kolom.push(ringkas ? "var(--lebar-ringkas)" : "minmax(var(--lebar-hari), 1fr)");
    });
    gulung.style.setProperty("--kolom", kolom.join(" "));
  }

  function terapkan() {
    aturKolom();
    document.querySelectorAll("[data-pilih-hari]").forEach((t) =>
      t.setAttribute("aria-pressed", String(Number(t.dataset.pilihHari) === keadaan.hari)));
    [["[data-kolom]", "kolom"], ["[data-panel-hari]", "panelHari"], ["[data-agenda-hari]", "agendaHari"]]
      .forEach(([pilih, kunci]) => document.querySelectorAll(pilih).forEach((el) =>
        el.classList.toggle("dipilih", Number(el.dataset[kunci]) === keadaan.hari)));

    const papan = document.getElementById("papan");
    papan.classList.toggle("mode-hari", keadaan.tampilan === "hari");
    document.querySelectorAll("[data-tampilan]").forEach((t) =>
      t.setAttribute("aria-pressed", String(t.dataset.tampilan === keadaan.tampilan)));

    if (keadaan.sorot && !document.querySelector(`[data-sorot="${keadaan.sorot}"]`)) keadaan.sorot = null;
    document.querySelectorAll("[data-sorot]").forEach((t) =>
      t.setAttribute("aria-pressed", String(t.dataset.sorot === keadaan.sorot)));
    // Saat satu deadline disorot, blok lain diredupkan
    papan.querySelectorAll(".blok, .blok-tenggat, .baris-hp").forEach((el) =>
      el.classList.toggle("redup", Boolean(keadaan.sorot) && el.dataset.dl !== keadaan.sorot));

    // Filter kategori: blok kategori lain diredupkan (bukan disembunyikan) supaya konteks waktu tetap terlihat
    if (keadaan.filterKat !== "semua" && !document.querySelector(`[data-filter-kat="${keadaan.filterKat}"]`)) keadaan.filterKat = "semua";
    document.querySelectorAll("[data-filter-kat]").forEach((t) =>
      t.setAttribute("aria-pressed", String(t.dataset.filterKat === keadaan.filterKat)));
    papan.querySelectorAll("[data-kat]").forEach((el) =>
      el.classList.toggle("redup-kat", keadaan.filterKat !== "semua" && el.dataset.kat !== keadaan.filterKat));
    papan.querySelectorAll(".blok-tenggat").forEach((el) =>
      el.classList.toggle("redup-kat", keadaan.filterKat !== "semua" && keadaan.filterKat !== "persiapan"));
    papan.querySelectorAll("[data-legenda-kat]").forEach((el) =>
      el.classList.toggle("redup-kat", keadaan.filterKat !== "semua" && el.dataset.legendaKat !== keadaan.filterKat));

    // Filter panel deadline: Semua / Akademik / Non-akademik
    document.querySelectorAll("[data-filter-dl]").forEach((t) =>
      t.setAttribute("aria-pressed", String(t.dataset.filterDl === keadaan.filterDl)));
    document.querySelectorAll(".baris-dl[data-grup]").forEach((el) => {
      el.hidden = keadaan.filterDl !== "semua" && el.dataset.grup !== keadaan.filterDl;
    });
    document.querySelectorAll(".daftar-dl").forEach((ul) => {
      const kosong = !Array.from(ul.children).some((li) => !li.hidden);
      ul.hidden = kosong;
      const judul = ul.previousElementSibling;
      if (judul && judul.classList.contains("judul-kelompok")) judul.hidden = kosong;
    });
  }

  function saringBannerBiarkan() {
    document.querySelectorAll(".banner-kurang[data-banner-dl]").forEach((el) => {
      const id = el.dataset.bannerDl;
      const kurang = el.dataset.kurangJam;
      try {
        if (localStorage.getItem(`prakira-abaikan-${id}`) === String(kurang)) el.hidden = true;
      } catch (err) { /* localStorage tidak tersedia */ }
    });
  }

  function sorotBerubah(daftarId) {
    if (!daftarId || !daftarId.length) return;
    daftarId.forEach((id) => {
      document.querySelectorAll(`[data-sesi-id="${id}"]`).forEach((el) => {
        el.classList.add("baru-berubah");
        setTimeout(() => el.classList.remove("baru-berubah"), 2000);
      });
    });
  }

  async function muatUlang(hasil) {
    const r = await fetch(location.href, { headers: { "X-Requested-With": "fetch" } });
    const dokumen = new DOMParser().parseFromString(await r.text(), "text/html");
    const baru = dokumen.getElementById("isi-rencana");
    if (!r.ok || !baru) { location.reload(); return; }
    const gulung = window.scrollY;
    isi().replaceWith(baru);
    // Data kegiatan dan pilihan kegiatan di dialog deadline ada di luar #isi-rencana
    const dataBaru = dokumen.getElementById("data-kegiatan");
    if (dataBaru) document.getElementById("data-kegiatan").textContent = dataBaru.textContent;
    const pilihBaru = dokumen.querySelector('#form-deadline select[name="kegiatan_id"]');
    const pilihLama = document.querySelector('#form-deadline select[name="kegiatan_id"]');
    if (pilihBaru && pilihLama) pilihLama.replaceChildren(...pilihBaru.children);
    window.scrollTo(0, gulung);
    terapkan();
    saringBannerBiarkan();
    if (hasil && hasil.id_berubah) sorotBerubah(hasil.id_berubah);
  }

  // ---------- PATCH sesi ----------
  const dialogSesi = document.getElementById("dialog-sesi");
  const errorSesi = document.getElementById("error-sesi");

  async function ubahSesi(id, badan, pesanSukses) {
    try {
      const r = await fetch(urlId(dialogSesi.dataset.url, id), {
        method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(badan),
      });
      const data = await r.json();
      if (!r.ok) throw new Error(data.error || "Perubahan gagal disimpan.");
      if (dialogSesi.open) dialogSesi.close();
      await muatUlang(data);
      window.tampilkanToast(data.pesan || pesanSukses);
    } catch (e) {
      const pesan = e instanceof TypeError ? "Gagal menghubungi server. Coba lagi ya." : e.message;
      if (dialogSesi.open) { errorSesi.textContent = pesan; errorSesi.hidden = false; }
      else {
        try { await muatUlang(); } catch (gagal) { /* server tidak terjangkau: tampilan lama dipertahankan */ }
        window.tampilkanToast(pesan);
        document.querySelectorAll("[data-centang]").forEach((t) => { t.disabled = false; });
      }
    }
  }

  let sesiAktif = null;
  function bukaSesi(data) {
    if (data.selesai) {
      window.CatatSesi.buka(data, muatUlang);
      return;
    }
    sesiAktif = data;
    errorSesi.hidden = true;
    document.getElementById("judul-sesi").textContent = data.label;
    const tgl = new Date(data.tanggal + "T00:00:00")
      .toLocaleDateString("id-ID", { weekday: "long", day: "numeric", month: "long" });
    document.getElementById("info-sesi").textContent =
      `${tgl}, ${data.sub}. Untuk ${data.judul}.`;
    document.getElementById("sesi-selesai").textContent = "Catat sesi";
    const kunci = document.getElementById("sesi-kunci");
    kunci.textContent = data.dikunci ? "Buka kunci" : "Kunci di sini";
    kunci.hidden = false;
    const form = document.getElementById("form-pindah");
    form.hidden = false;
    form.elements.tanggal.value = data.tanggal;
    form.elements.jam_mulai.value = data.jam;
    dialogSesi.showModal();
  }

  document.getElementById("sesi-selesai").addEventListener("click", () => {
    const data = sesiAktif;
    if (dialogSesi.open) dialogSesi.close();
    if (data) window.CatatSesi.buka(data, muatUlang);
  });
  document.getElementById("sesi-kunci").addEventListener("click", () =>
    ubahSesi(sesiAktif.id, { dikunci: !sesiAktif.dikunci },
      sesiAktif.dikunci ? "Kunci dibuka." : "Sesi dikunci."));
  document.getElementById("form-pindah").addEventListener("submit", (e) => {
    e.preventDefault();
    const f = e.target.elements;
    ubahSesi(sesiAktif.id, { tanggal: f.tanggal.value, jam_mulai: f.jam_mulai.value }, "Sesi dipindah dan dikunci.");
  });

  // ---------- Drag & drop sesi di grid ----------
  let geser = null;
  let abaikanKlik = false;

  document.addEventListener("pointerdown", (e) => {
    const el = e.target.closest(".kolom-waktu .blok-sesi:not(.selesai)");
    if (!el || e.button !== 0) return;
    const kotak = el.getBoundingClientRect();
    geser = { el, x: e.clientX, y: e.clientY, selisihY: e.clientY - kotak.top, aktif: false };
    el.setPointerCapture(e.pointerId);
  });

  document.addEventListener("pointermove", (e) => {
    if (!geser) return;
    const dx = e.clientX - geser.x, dy = e.clientY - geser.y;
    if (!geser.aktif && Math.hypot(dx, dy) < 6) return;
    geser.aktif = true;
    geser.el.classList.add("digeser");
    geser.el.style.transform = `translate(${dx}px, ${dy}px) scale(1.02)`;
  });

  function akhiriGeser(e, batal) {
    if (!geser) return;
    const { el, aktif, selisihY } = geser;
    geser = null;
    if (!aktif) return;
    abaikanKlik = true;
    setTimeout(() => { abaikanKlik = false; }, 50);
    el.classList.remove("digeser");
    el.style.transform = "";
    if (batal) return;
    const kolom = document.elementsFromPoint(e.clientX, e.clientY)
      .map((x) => x.closest(".kolom-waktu")).find(Boolean);
    if (!kolom) return;
    const atas = e.clientY - kolom.getBoundingClientRect().top - selisihY;
    const jamAwal = Number(document.getElementById("papan").dataset.jamAwal);
    let menit = jamAwal * 60 + Math.round((atas / tinggiJam()) * 2) * 30; // kelipatan 30 menit
    menit = Math.min(Math.max(menit, 0), 23 * 60 + 30);
    const jam = String(Math.floor(menit / 60)).padStart(2, "0") + ":" + String(menit % 60).padStart(2, "0");
    const data = JSON.parse(el.dataset.sesi);
    if (data.tanggal === kolom.dataset.tanggal && data.jam === jam) return;
    ubahSesi(data.id, { tanggal: kolom.dataset.tanggal, jam_mulai: jam }, "Sesi dipindah dan dikunci.");
  }
  document.addEventListener("pointerup", (e) => akhiriGeser(e, false));
  document.addEventListener("pointercancel", (e) => akhiriGeser(e, true));

  // ---------- Dialog deadline ----------
  const dialogDl = document.getElementById("dialog-deadline");
  const formDl = document.getElementById("form-deadline");
  const pilihMatkul = formDl.elements.jadwal_id;
  const pilihPertemuan = formDl.elements.pertemuan;
  const isianEstimasi = formDl.elements.estimasi_jam;
  const isianProgres = formDl.elements.progres;
  let modeEdit = false;

  const nilaiRadio = (nama) => formDl.elements[nama].value;
  const setRadio = (nama, nilai) =>
    formDl.querySelectorAll(`input[name="${nama}"]`).forEach((r) => { r.checked = r.value === String(nilai); });

  const pilihKegiatan = formDl.elements.kegiatan_id;
  const pilihKemunculan = formDl.elements.kemunculan;

  // Kategori menentukan pilihan tempat: "di kelas" hanya akademik, "di kegiatan" hanya non-akademik
  function aturKategori() {
    const akademik = (nilaiRadio("kategori") || "akademik") === "akademik";
    formDl.querySelectorAll("[data-untuk-kategori]").forEach((l) => {
      l.hidden = (l.dataset.untukKategori === "akademik") !== akademik;
    });
    const tempat = nilaiRadio("tempat");
    if ((akademik && tempat === "kegiatan") || (!akademik && tempat === "kelas")) setRadio("tempat", "kumpul");
  }

  function tampilkanTempat() {
    const tempat = nilaiRadio("tempat");
    dialogDl.querySelectorAll("[data-panel-tempat]").forEach((p) => {
      const aktif = p.dataset.panelTempat === tempat;
      p.hidden = !aktif;
    });
    pilihMatkul.required = pilihPertemuan.required = tempat === "kelas";
    pilihKegiatan.required = pilihKemunculan.required = tempat === "kegiatan";
    formDl.elements.tanggal.required = tempat === "kumpul";
    pratinjau();
  }

  async function muatKemunculan(terpilih) {
    const info = document.getElementById("info-kemunculan");
    const opsi = pilihKegiatan.selectedOptions[0];
    info.textContent = pilihKegiatan.value ? `Jam otomatis dari kegiatan: ${opsi.dataset.info}` : info.textContent;
    pilihKemunculan.replaceChildren(new Option(pilihKegiatan.value ? "Pilih tanggal" : "Pilih kegiatan dulu", ""));
    if (!pilihKegiatan.value) return pratinjau();
    try {
      const r = await fetch(urlId(dialogDl.dataset.urlKemunculan, pilihKegiatan.value));
      (await r.json()).kemunculan.forEach((p) => pilihKemunculan.add(new Option(p.teks, p.tanggal)));
      if (terpilih && !Array.from(pilihKemunculan.options).some((o) => o.value === terpilih)) {
        pilihKemunculan.add(new Option(terpilih, terpilih), 1);
      }
      pilihKemunculan.value = terpilih || (pilihKemunculan.options.length === 2 ? pilihKemunculan.options[1].value : "");
    } catch (e) {
      info.textContent = "Gagal memuat tanggal kegiatan. Coba pilih lagi.";
    }
    pratinjau();
  }

  // Daftar pertemuan sengaja tidak memilih otomatis: presentasi bisa masih beberapa minggu lagi
  async function muatPertemuan(terpilih) {
    const info = document.getElementById("info-pertemuan");
    const opsi = pilihMatkul.selectedOptions[0];
    info.textContent = pilihMatkul.value ? `Jam otomatis dari jadwal: ${opsi.dataset.info}` : "";
    pilihPertemuan.replaceChildren(new Option(pilihMatkul.value ? "Pilih pertemuan" : "Pilih mata kuliah dulu", ""));
    if (!pilihMatkul.value) return pratinjau();
    try {
      const r = await fetch(`${dialogDl.dataset.urlPertemuan}?jadwal_id=${pilihMatkul.value}`);
      (await r.json()).pertemuan.forEach((p) => pilihPertemuan.add(new Option(p.teks, p.tanggal)));
      // Saat mengedit, pertemuan lama yang sudah lewat tetap bisa dipilih
      if (terpilih && !Array.from(pilihPertemuan.options).some((o) => o.value === terpilih)) {
        pilihPertemuan.add(new Option(terpilih, terpilih), 1);
      }
      pilihPertemuan.value = terpilih || "";
    } catch (e) {
      info.textContent = "Gagal memuat daftar pertemuan. Coba pilih lagi.";
    }
    pratinjau();
  }

  async function muatEstimasi(pakaiSaran) {
    const asal = document.getElementById("asal-estimasi");
    try {
      const r = await fetch(`${dialogDl.dataset.urlEstimasi}?jenis=${nilaiRadio("jenis")}&bobot=${nilaiRadio("bobot")}`);
      const data = await r.json();
      if (!r.ok) throw new Error(data.error);
      asal.textContent = data.kalimat;
      if (pakaiSaran) isianEstimasi.value = data.saran;
    } catch (e) {
      asal.textContent = "";
    }
    pratinjau();
  }

  // Jumlah blok mengikuti aturan pemecahan di services/penjadwal.py (60-120 menit)
  function jumlahBlok(menit) {
    let n = 0;
    while (menit > 0) {
      let blok = menit;
      if (menit > 120) blok = menit - 90 < 60 ? menit - 60 : 90;
      menit -= blok;
      n += 1;
    }
    return n;
  }

  function pratinjau() {
    const el = document.getElementById("pratinjau-sesi");
    const jam = Number(isianEstimasi.value) || 0;
    const progres = modeEdit ? Number(isianProgres.value) : 0;
    const sisa = jam * (100 - progres) / 100;
    const sesi = jumlahBlok(Math.ceil(sisa * 2) * 30);
    const tempat = nilaiRadio("tempat");
    const tanggal = tempat === "kelas" ? pilihPertemuan.value
      : tempat === "kegiatan" ? pilihKemunculan.value : formDl.elements.tanggal.value;
    const batas = tanggal
      ? new Date(tanggal + "T00:00:00").toLocaleDateString("id-ID", { weekday: "short", day: "numeric", month: "short" })
      : "tenggat";
    el.textContent = sesi
      ? `Sisa sekitar ${angka(sisa)} jam akan dibagi jadi kira-kira ${sesi} sesi persiapan di hari-hari yang lebih ringan sebelum ${batas}.`
      : "Tidak ada sisa persiapan yang perlu dijadwalkan.";
  }

  function bukaDeadline(data, pakaiSaran) {
    modeEdit = Boolean(data && data.id);
    formDl.reset();
    const nilai = Object.assign({ judul: "", singkatan: "", jenis: "tugas", bobot: 2, tempat: "kumpul", jadwal_id: "",
      kategori: "akademik", kegiatan_id: "",
      tanggal: "", jam: "23:59", estimasi_jam: "", progres: 0, prioritas: false }, data || {});
    ["judul", "singkatan", "tanggal", "jam", "estimasi_jam"].forEach((n) => { formDl.elements[n].value = nilai[n]; });
    setRadio("jenis", nilai.jenis);
    setRadio("bobot", nilai.bobot);
    setRadio("kategori", nilai.kategori || "akademik");
    setRadio("tempat", nilai.tempat);
    pilihMatkul.value = String(nilai.jadwal_id || "");
    pilihKegiatan.value = String(nilai.kegiatan_id || "");
    aturKategori();

    document.getElementById("judul-form-deadline").textContent = modeEdit ? "Edit deadline" : "Tambah deadline";
    formDl.action = modeEdit ? urlId(dialogDl.dataset.urlEdit, nilai.id) : dialogDl.dataset.urlTambah;
    document.getElementById("baris-progres").hidden = !modeEdit;
    document.getElementById("baris-prioritas").hidden = !modeEdit;
    formDl.elements.prioritas.checked = Boolean(nilai.prioritas);
    isianProgres.disabled = !modeEdit;
    isianProgres.step = Number(nilai.progres) % 5 ? 1 : 5;
    isianProgres.value = nilai.progres;
    document.querySelector("#baris-progres output").textContent = nilai.progres;

    const aksi = document.getElementById("aksi-edit-deadline");
    aksi.hidden = !modeEdit;
    if (modeEdit) {
      document.getElementById("form-selesai-deadline").action = urlId(dialogDl.dataset.urlSelesai, nilai.id);
      document.getElementById("form-hapus-deadline").action = urlId(dialogDl.dataset.urlHapus, nilai.id);
      const formSelesai = document.getElementById("form-selesai-deadline");
      formSelesai.querySelector("span").textContent = nilai.selesai ? "Buka lagi" : "Tandai selesai";
      formSelesai.dataset.tanyaJam = nilai.selesai ? "" : String(nilai.jam_tercatat || "");
    }
    tampilkanTempat();
    const pertemuan = nilai.pertemuan || (nilai.tempat === "kelas" ? nilai.tanggal : "");
    muatPertemuan(pertemuan);
    muatKemunculan(nilai.kemunculan || (nilai.tempat === "kegiatan" ? nilai.tanggal : ""));
    muatEstimasi(pakaiSaran);
    if (!dialogDl.open) dialogDl.showModal();
  }

  formDl.addEventListener("change", (e) => {
    if (e.target.name === "kategori") {
      aturKategori();
      tampilkanTempat();
    } else if (e.target.name === "jenis") {
      // Default: kuis, presentasi, dan ujian terjadi di kelas (atau di kegiatan); sisanya dikumpulkan
      const diAcara = ["kuis", "presentasi", "ujian"].includes(e.target.value);
      const akademik = (nilaiRadio("kategori") || "akademik") === "akademik";
      setRadio("tempat", diAcara ? (akademik ? "kelas" : "kegiatan") : "kumpul");
      tampilkanTempat();
      muatEstimasi(true);
    } else if (e.target.name === "bobot") muatEstimasi(true);
    else if (e.target.name === "tempat") tampilkanTempat();
    else if (e.target.name === "jadwal_id") muatPertemuan("");
    else if (e.target.name === "kegiatan_id") muatKemunculan("");
    else pratinjau();
  });
  formDl.addEventListener("input", (e) => {
    if (e.target === isianProgres) document.querySelector("#baris-progres output").textContent = e.target.value;
    if (e.target === isianProgres || e.target === isianEstimasi) pratinjau();
  });
  dialogDl.querySelectorAll("[data-geser]").forEach((t) => t.addEventListener("click", () => {
    const baru = (Number(isianEstimasi.value) || 0) + Number(t.dataset.geser);
    isianEstimasi.value = Math.min(100, Math.max(0.5, Math.round(baru * 2) / 2));
    pratinjau();
  }));

  // ---------- Dialog edit jadwal ----------
  const dialogJadwal = document.getElementById("dialog-jadwal");
  function bukaJadwal(id, data) {
    const ringkas = document.getElementById("ringkas-jadwal");
    const detail = data.detail || null;
    ringkas.hidden = !detail;
    if (detail) {
      ringkas.querySelectorAll("[data-rj]").forEach((dd) => { dd.textContent = detail[dd.dataset.rj] || "–"; });
      ringkas.querySelectorAll(".rj-agenda").forEach((el) => { el.hidden = !detail.agenda; });
    }
    const form = document.getElementById("form-jadwal");
    Object.entries(data).forEach(([nama, nilai]) => {
      if (form.elements[nama]) form.elements[nama].value = nilai;
    });
    form.action = urlId(dialogJadwal.dataset.url, id);
    document.getElementById("form-hapus-jadwal").action = urlId(dialogJadwal.dataset.urlHapus, id);
    dialogJadwal.showModal();
  }

  async function kirimBanner(url, badan) {
    try {
      const r = await fetch(url, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(badan),
      });
      const data = await r.json();
      if (!r.ok) throw new Error(data.error || "Perubahan gagal disimpan.");
      await muatUlang(data);
      window.tampilkanToast(data.pesan);
    } catch (err) {
      window.tampilkanToast(err instanceof TypeError ? "Gagal menghubungi server. Coba lagi ya." : err.message);
    }
  }

  // ---------- Klik (delegasi, supaya tetap jalan setelah isi dimuat ulang) ----------
  document.addEventListener("click", (e) => {
    if (abaikanKlik) { e.preventDefault(); return; }
    const t = (pilih) => e.target.closest(pilih);
    let el;
    if ((el = t("[data-pilih-hari]"))) {
      keadaan.hari = Number(el.dataset.pilihHari);
      if (el.classList.contains("ringkas")) keadaan.dibuka.add(keadaan.hari);
      terapkan();
    } else if ((el = t(".kolom-waktu.ringkas:not(.dibuka)"))) {
      keadaan.dibuka.add(Number(el.dataset.kolom));
      terapkan();
    }
    else if ((el = t("[data-tampilan]"))) { keadaan.tampilan = el.dataset.tampilan; terapkan(); }
    else if ((el = t("[data-filter-kat]"))) { keadaan.filterKat = el.dataset.filterKat; terapkan(); }
    else if ((el = t("[data-filter-dl]"))) { keadaan.filterDl = el.dataset.filterDl; terapkan(); }
    else if ((el = t("[data-buka-impor]"))) {
      const menu = el.closest("details");
      if (menu) menu.open = false;
      const dialogImpor = document.getElementById("dialog-impor");
      dialogImpor.showModal();
      const tab = dialogImpor.querySelector(`[data-tab="${el.dataset.bukaImpor}"]`);
      if (tab) tab.click();
    }
    else if ((el = t("[data-sorot]"))) {
      keadaan.sorot = keadaan.sorot === el.dataset.sorot ? null : el.dataset.sorot;
      terapkan();
    } else if ((el = t("[data-centang]"))) {
      window.CatatSesi.buka(JSON.parse(el.dataset.sesi), muatUlang);
    } else if ((el = t("[data-aksi-kapasitas]"))) {
      kirimBanner(isi().dataset.urlKapasitas, JSON.parse(el.dataset.aksiKapasitas));
    } else if ((el = t("[data-aksi-prioritas]"))) {
      kirimBanner(urlId(isi().dataset.urlPrioritas, el.dataset.aksiPrioritas), { prioritas: true });
    } else if ((el = t("[data-aksi-turunkan]"))) {
      e.preventDefault();
      bukaDeadline(JSON.parse(el.dataset.aksiTurunkan), false);
      isianEstimasi.focus();
    } else if ((el = t("[data-aksi-biarkan]"))) {
      const id = el.dataset.aksiBiarkan;
      const kurang = el.dataset.kurang;
      try { localStorage.setItem(`prakira-abaikan-${id}`, String(kurang)); } catch (err) { /* abaikan */ }
      const banner = el.closest(".banner-kurang");
      if (banner) banner.hidden = true;
    } else if (t("[data-deadline-baru]")) {
      const menu = t("[data-deadline-baru]").closest("details");
      if (menu) menu.open = false;
      bukaDeadline(null, true);
    }
    else if ((el = t("[data-deadline]"))) bukaDeadline(JSON.parse(el.dataset.deadline), false);
    else if ((el = t("[data-sesi]"))) bukaSesi(JSON.parse(el.dataset.sesi));
    else if ((el = t("[data-jadwal]"))) bukaJadwal(el.dataset.jadwalId, JSON.parse(el.dataset.jadwal));
  });

  // Dialog yang gagal validasi dibuka lagi dengan isian terakhir (dibuka oleh ui.js)
  if (dialogDl.dataset.isi) {
    const data = JSON.parse(dialogDl.dataset.isi);
    bukaDeadline(data, false);
  }
  // Draf dari bot Telegram ("Ubah di web"): dialog deadline dibuka dengan isian hasil bacaan
  const isianDraf = document.getElementById("isian-draf");
  if (isianDraf) {
    const draf = JSON.parse(isianDraf.textContent);
    if (draf.jenis === "deadline") bukaDeadline(draf.isi, false);
  }
  const editParam = new URLSearchParams(location.search).get("edit");
  if (editParam) {
    const tombolEdit = Array.from(document.querySelectorAll("[data-deadline]"))
      .find((b) => String(JSON.parse(b.dataset.deadline).id) === editParam);
    if (tombolEdit) {
      bukaDeadline(JSON.parse(tombolEdit.dataset.deadline), false);
      isianEstimasi.focus();
    }
  }

  // ---------- Tandai selesai: tanya total jam nyata (boleh dilewati) ----------
  const dialogJam = document.getElementById("dialog-jam-nyata");
  const isianJam = document.getElementById("isian-jam-nyata");
  document.getElementById("form-selesai-deadline").addEventListener("submit", (e) => {
    const form = e.target;
    if (form.querySelector("span").textContent === "Buka lagi") return;
    e.preventDefault();
    const formJam = document.getElementById("form-jam-nyata");
    formJam.action = form.action;
    isianJam.value = Number(form.dataset.tanyaJam) || "";
    dialogDl.close();
    dialogJam.showModal();
    isianJam.focus();
  });
  dialogJam.querySelectorAll("[data-geser-nyata]").forEach((t) => t.addEventListener("click", () => {
    const baru = (Number(isianJam.value) || 0) + Number(t.dataset.geserNyata);
    isianJam.value = Math.min(100, Math.max(0.5, Math.round(baru * 2) / 2));
  }));
  document.getElementById("form-jam-nyata").addEventListener("submit", (e) => {
    // "Lewati" mengirim form tanpa angka
    if (e.submitter && e.submitter.name === "lewati") isianJam.value = "";
  });

  // ---------- Dialog Kelola: daftar pertemuan dimuat saat "Pisahkan" dibuka ----------
  const dialogKelola = document.getElementById("dialog-kelola");
  dialogKelola.addEventListener("toggle", async (e) => {
    const lipat = e.target.closest ? e.target.closest("[data-isi-jadwal]") : null;
    if (!lipat || !lipat.open || lipat.dataset.dimuat) return;
    const daftar = lipat.querySelector(".daftar-pisah");
    try {
      const r = await fetch(dialogKelola.dataset.urlIsi + encodeURIComponent(lipat.dataset.isiJadwal));
      const data = await r.json();
      if (!r.ok) throw new Error(data.error);
      daftar.replaceChildren(...data.pertemuan.map((j) => {
        const li = document.createElement("li");
        const label = document.createElement("label");
        label.className = "centang-baris";
        const kotak = document.createElement("input");
        Object.assign(kotak, { type: "checkbox", name: "id", value: String(j.id) });
        const teks = document.createElement("span");
        teks.textContent = j.matkul + " ";
        const kecil = document.createElement("small");
        kecil.textContent = `${j.hari} ${j.jam}`;
        teks.appendChild(kecil);
        label.append(kotak, teks);
        li.appendChild(label);
        return li;
      }));
      lipat.dataset.dimuat = "1";
    } catch (err) {
      daftar.innerHTML = "<li>Gagal memuat. Tutup lalu buka lagi.</li>";
    }
  }, true);

  document.addEventListener("prakira:berubah", (e) => {
    e.preventDefault();
    muatUlang(e.detail);
  });

  terapkan();
  saringBannerBiarkan();
})();
