// Dialog Kegiatan (tambah, ketik cepat, detail, edit, liburkan, hapus) dan impor .ics sebagai kegiatan.
// Dipakai di Beranda, Rencana, dan Profil. Setelah data berubah, event "prakira:berubah" dikirim;
// halaman yang mendengarkan memuat ulang bagiannya sendiri (preventDefault), selain itu halaman dimuat ulang.
(function () {
  "use strict";

  const dialog = document.getElementById("dialog-kegiatan");
  if (!dialog) return;
  const form = document.getElementById("form-kegiatan");
  const el = (id) => document.getElementById(id);
  const urlId = (templat, id) => templat.replace(/\/0(?=\/|$)/, "/" + id);
  const pesanGagal = (e) => (e instanceof TypeError ? "Gagal menghubungi server. Coba lagi ya." : e.message);
  const NAMA_HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"];
  let aktif = { id: null, tanggal: null, berulang: null };

  // Toast yang perlu tampil setelah halaman dimuat ulang
  try {
    const tunda = sessionStorage.getItem("prakira-toast");
    if (tunda) { sessionStorage.removeItem("prakira-toast"); setTimeout(() => window.tampilkanToast(tunda), 300); }
  } catch (e) { /* sessionStorage tidak tersedia */ }

  function kabari(data) {
    const ev = new CustomEvent("prakira:berubah", { cancelable: true, detail: data });
    if (document.dispatchEvent(ev)) {
      try { sessionStorage.setItem("prakira-toast", data.pesan || ""); } catch (e) { /* abaikan */ }
      location.reload();
      return;
    }
    window.tampilkanToast(data.pesan);
  }

  async function kirim(url, metode, badan) {
    const r = await fetch(url, {
      method: metode, headers: { "Content-Type": "application/json" },
      body: badan === undefined ? undefined : JSON.stringify(badan),
    });
    const data = await r.json();
    if (!r.ok) throw new Error(data.error || "Ada yang salah, coba lagi ya.");
    return data;
  }

  // ---------- Isi dan baca form ----------
  const radio = (nama) => form.querySelectorAll(`input[name="${nama}"]`);
  const setRadio = (nama, nilai) => radio(nama).forEach((r) => { r.checked = r.value === String(nilai); });
  const nilaiRadio = (nama) => (Array.from(radio(nama)).find((r) => r.checked) || {}).value || "";

  function tampilkanBerulang() {
    const berulang = nilaiRadio("berulang") || "sekali";
    form.querySelectorAll("[data-untuk-berulang]").forEach((x) => {
      x.hidden = x.dataset.untukBerulang !== berulang;
    });
    form.elements.tanggal.required = berulang === "sekali";
  }

  function isiForm(nilai) {
    form.reset();
    const v = Object.assign({ judul: "", kategori: "", tingkat: "normal", berulang: "sekali", tanggal: "",
      hari: 0, jam_mulai: "", jam_selesai: "", tempat: "", catatan: "",
      berlaku_sampai: dialog.dataset.akhirSemester }, nilai || {});
    ["judul", "tanggal", "jam_mulai", "jam_selesai", "tempat", "catatan"].forEach((n) => {
      form.elements[n].value = v[n] || "";
    });
    form.elements.hari.value = String(v.hari === null || v.hari === undefined ? 0 : v.hari);
    form.elements.berlaku_sampai.value = v.berlaku_sampai || "";
    setRadio("kategori", v.kategori || "");
    setRadio("tingkat", v.tingkat || "normal");
    setRadio("berulang", v.berulang || "sekali");
    tampilkanBerulang();
  }

  function bacaForm() {
    const f = form.elements;
    const berulang = nilaiRadio("berulang") || "sekali";
    const isian = {
      judul: f.judul.value.trim(), kategori: nilaiRadio("kategori"), tingkat: nilaiRadio("tingkat") || "normal",
      berulang, jam_mulai: f.jam_mulai.value, jam_selesai: f.jam_selesai.value,
      tempat: f.tempat.value.trim(), catatan: f.catatan.value.trim(),
    };
    if (berulang === "sekali") {
      isian.tanggal = f.tanggal.value;
    } else {
      isian.hari = Number(f.hari.value);
      isian.berlaku_sampai = f.berlaku_sampai.value; // kosong = tanpa batas
    }
    return isian;
  }

  function tulisError(teks) {
    const p = el("error-kegiatan");
    p.textContent = teks || "";
    p.hidden = !teks;
  }

  // ---------- Bentrok (hanya peringatan) ----------
  let jedaBentrok = null;
  async function cekBentrok() {
    const kotak = el("bentrok-kegiatan");
    const isian = bacaForm();
    if (!isian.jam_mulai || !isian.jam_selesai || !isian.kategori) { kotak.hidden = true; return; }
    try {
      const data = await kirim(dialog.dataset.urlBentrok, "POST", Object.assign({ id: aktif.id }, isian));
      kotak.textContent = data.bentrok.length
        ? data.bentrok.join(". ") + ". Tetap bisa disimpan."
        : "";
      kotak.hidden = !data.bentrok.length;
    } catch (e) { kotak.hidden = true; }
  }
  form.addEventListener("change", (e) => {
    if (e.target.name === "berulang") tampilkanBerulang();
    clearTimeout(jedaBentrok);
    jedaBentrok = setTimeout(cekBentrok, 300);
  });

  // ---------- Buka dialog ----------
  function teksWaktu(k, tanggal) {
    const jam = `${k.jam_mulai.replace(":", ".")}–${k.jam_selesai.replace(":", ".")}`;
    if (k.berulang === "mingguan") return `Tiap ${NAMA_HARI[k.hari]}, ${jam}`;
    const tgl = new Date((tanggal || k.tanggal) + "T00:00:00")
      .toLocaleDateString("id-ID", { weekday: "long", day: "numeric", month: "long" });
    return `${tgl}, ${jam}`;
  }

  // isian: nilai awal; opsi: {id, tanggal (kemunculan yang diklik), detail (true = tampilkan ringkasan)}
  function buka(isian, opsi) {
    opsi = opsi || {};
    aktif = { id: opsi.id || null, tanggal: opsi.tanggal || null, berulang: (isian || {}).berulang || null };
    const edit = Boolean(aktif.id);
    isiForm(isian);
    tulisError("");
    el("bentrok-kegiatan").hidden = true;
    el("status-ketik-cepat").textContent = "";
    el("isian-ketik-cepat").value = "";
    el("judul-kegiatan").textContent = edit ? (opsi.detail ? "Detail kegiatan" : "Edit kegiatan") : "Tambah kegiatan";
    el("ketik-cepat").hidden = edit;
    el("aksi-edit-kegiatan").hidden = !edit;
    const libur = el("tombol-libur-kegiatan");
    libur.hidden = !(edit && aktif.berulang === "mingguan" && aktif.tanggal);
    el("tombol-hapus-kegiatan").querySelector("span").textContent = aktif.berulang === "mingguan" ? "Hapus semua" : "Hapus";

    const ringkas = el("ringkas-kegiatan");
    ringkas.hidden = !(edit && opsi.detail);
    if (!ringkas.hidden) {
      const nilai = {
        judul: isian.judul,
        kategori: `${opsi.kategoriNama || isian.kategori} · tingkat ${isian.tingkat}`,
        waktu: teksWaktu(isian, aktif.tanggal),
        tempat: isian.tempat || "–",
      };
      ringkas.querySelectorAll("[data-rk]").forEach((dd) => { dd.textContent = nilai[dd.dataset.rk]; });
    }
    if (!dialog.open) dialog.showModal();
    if (!edit) el("isian-ketik-cepat").focus();
    if (edit) cekBentrok();
  }
  window.Kegiatan = { buka };

  // ---------- Ketik cepat ----------
  el("tombol-isi-otomatis").addEventListener("click", async () => {
    const tombol = el("tombol-isi-otomatis");
    const status = el("status-ketik-cepat");
    const teks = el("isian-ketik-cepat").value.trim();
    if (!teks) { status.textContent = "Tulis kegiatannya dulu."; return; }
    tombol.disabled = true;
    tombol.classList.add("memuat");
    status.textContent = "Membaca…";
    try {
      const data = await kirim(dialog.dataset.urlEkstrak, "POST", { teks });
      const isian = data.isian;
      isiForm(Object.assign({}, isian, {
        kategori: isian.kategori || "",
        berlaku_sampai: isian.berulang === "mingguan" ? dialog.dataset.akhirSemester : "",
      }));
      const nama = { judul: "judul", kategori: "kategori", tanggal: "tanggal", hari: "hari",
        jam_mulai: "jam mulai", jam_selesai: "jam selesai" };
      const cek = (isian.perlu_dicek || []).map((k) => nama[k] || k);
      status.textContent = cek.length
        ? `Sudah diisi. Cek lagi: ${cek.join(", ")}.`
        : "Sudah diisi. Periksa lalu tekan Simpan.";
      cekBentrok();
    } catch (e) {
      status.textContent = pesanGagal(e);
    } finally {
      tombol.disabled = false;
      tombol.classList.remove("memuat");
    }
  });
  el("isian-ketik-cepat").addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); el("tombol-isi-otomatis").click(); }
  });

  // ---------- Simpan, liburkan, hapus ----------
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const tombol = el("tombol-simpan-kegiatan");
    tombol.disabled = true;
    tulisError("");
    try {
      const data = aktif.id
        ? await kirim(urlId(dialog.dataset.urlSatu, aktif.id), "PATCH", bacaForm())
        : await kirim(dialog.dataset.url, "POST", bacaForm());
      dialog.close();
      if (data.bentrok && data.bentrok.length) data.pesan += " " + data.bentrok[0] + ".";
      kabari(data);
    } catch (err) {
      tulisError(pesanGagal(err));
    } finally {
      tombol.disabled = false;
    }
  });

  el("tombol-libur-kegiatan").addEventListener("click", async () => {
    try {
      const data = await kirim(urlId(dialog.dataset.urlLibur, aktif.id), "POST", { tanggal: aktif.tanggal });
      dialog.close();
      kabari(data);
    } catch (err) { tulisError(pesanGagal(err)); }
  });

  async function hapus(id, berulang) {
    const tanya = berulang === "mingguan"
      ? "Hapus kegiatan ini untuk semua minggu? Kalau hanya minggu ini, pakai Liburkan minggu ini saja."
      : "Hapus kegiatan ini?";
    if (!window.confirm(tanya)) return;
    try {
      const data = await kirim(urlId(dialog.dataset.urlSatu, id), "DELETE");
      if (dialog.open) dialog.close();
      kabari(data);
    } catch (err) {
      if (dialog.open) tulisError(pesanGagal(err)); else window.tampilkanToast(pesanGagal(err));
    }
  }
  el("tombol-hapus-kegiatan").addEventListener("click", () => hapus(aktif.id, aktif.berulang));

  // ---------- Pemicu di halaman (delegasi) ----------
  const peta = () => {
    const data = el("data-kegiatan");
    return data ? JSON.parse(data.textContent) : {};
  };
  document.addEventListener("click", (e) => {
    let t;
    if ((t = e.target.closest("[data-kegiatan-baru]"))) {
      e.preventDefault();
      const menu = t.closest("details");
      if (menu) menu.open = false;
      buka(null);
    } else if ((t = e.target.closest("[data-kegiatan-id]"))) {
      const k = peta()[t.dataset.kegiatanId];
      if (k) buka(k, { id: k.id, tanggal: t.dataset.tanggal, detail: true, kategoriNama: t.dataset.kategoriNama });
    } else if ((t = e.target.closest("[data-kegiatan-edit]"))) {
      const k = JSON.parse(t.dataset.kegiatanEdit);
      buka(k, { id: k.id });
    } else if ((t = e.target.closest("[data-kegiatan-hapus]"))) {
      hapus(t.dataset.kegiatanHapus, t.dataset.berulang);
    }
  });

  // ---------- Impor .ics sebagai kegiatan (dialog Impor, tab File) ----------
  const panelFile = el("panel-file");
  if (!panelFile) return;
  const sebagai = () => (panelFile.querySelector('input[name="masuk_sebagai"]:checked') || {}).value || "jadwal";
  function aturSebagai() {
    const keg = sebagai() === "kegiatan";
    panelFile.querySelectorAll("[data-untuk-sebagai]").forEach((x) => { x.hidden = x.dataset.untukSebagai !== (keg ? "kegiatan" : "jadwal"); });
    const berkas = panelFile.querySelector('input[name="berkas"]');
    berkas.accept = keg ? ".ics" : ".csv,.xlsx,.xls,.ics";
    panelFile.querySelectorAll('[data-untuk-sebagai="jadwal"] select, [data-untuk-sebagai="jadwal"] input')
      .forEach((x) => { x.disabled = keg; });
  }
  panelFile.addEventListener("change", (e) => { if (e.target.name === "masuk_sebagai") aturSebagai(); });
  aturSebagai();

  const wadahPratinjau = el("pratinjau-kegiatan");
  let barisIcs = [];
  function pilihan(nama, nilai, opsi) {
    const s = document.createElement("select");
    s.name = nama;
    s.setAttribute("aria-label", nama === "kategori" ? "Kategori" : "Tingkat beban");
    Object.entries(opsi).forEach(([k, v]) => s.add(new Option(v, k, false, k === nilai)));
    return s;
  }
  function tampilkanPratinjau(data) {
    barisIcs = data.kegiatan;
    const opsiKat = JSON.parse(wadahPratinjau.dataset.kategori);
    const opsiTingkat = JSON.parse(wadahPratinjau.dataset.tingkat);
    const daftar = el("isi-pratinjau-kegiatan");
    daftar.replaceChildren(...barisIcs.map((b, i) => {
      const li = document.createElement("li");
      li.className = "baris-pratinjau";
      const teks = document.createElement("span");
      const waktu = b.berulang === "mingguan" ? `Tiap ${NAMA_HARI[b.hari]}` : b.tanggal;
      teks.innerHTML = "<strong></strong><small></small>";
      teks.querySelector("strong").textContent = b.judul;
      teks.querySelector("small").textContent = ` ${waktu}, ${b.jam_mulai}–${b.jam_selesai}${b.tempat ? " · " + b.tempat : ""}`;
      const kat = pilihan("kategori", b.kategori, opsiKat);
      const tingkat = pilihan("tingkat", b.tingkat, opsiTingkat);
      kat.addEventListener("change", () => { barisIcs[i].kategori = kat.value; });
      tingkat.addEventListener("change", () => { barisIcs[i].tingkat = tingkat.value; });
      li.append(teks, kat, tingkat);
      return li;
    }));
    el("ringkasan-pratinjau-kegiatan").textContent = `${barisIcs.length} acara terbaca. Kategori dan tingkat bisa diubah per baris.`;
    const err = el("error-pratinjau-kegiatan");
    err.replaceChildren(...(data.errors || []).map((t) => { const li = document.createElement("li"); li.textContent = t; return li; }));
    wadahPratinjau.hidden = false;
  }

  panelFile.addEventListener("submit", async (e) => {
    if (sebagai() !== "kegiatan") return;
    e.preventDefault();
    const status = panelFile.querySelector(".status-impor");
    const badan = new FormData();
    const berkas = panelFile.querySelector('input[name="berkas"]').files[0];
    if (!berkas) { status.textContent = "Pilih file .ics dulu."; return; }
    badan.append("berkas", berkas);
    badan.append("kategori", panelFile.querySelector('select[name="kategori_ics"]').value);
    badan.append("tingkat", panelFile.querySelector('select[name="tingkat_ics"]').value);
    status.textContent = "Membaca file…";
    try {
      const r = await fetch(panelFile.dataset.urlIcsKegiatan, { method: "POST", body: badan });
      const data = await r.json();
      if (!r.ok) throw new Error(data.error);
      status.textContent = "";
      tampilkanPratinjau(data);
    } catch (err) {
      status.textContent = pesanGagal(err);
    }
  });

  el("simpan-pratinjau-kegiatan").addEventListener("click", async () => {
    try {
      const data = await kirim(wadahPratinjau.dataset.urlMassal, "POST", { kegiatan: barisIcs });
      wadahPratinjau.hidden = true;
      el("dialog-impor").close();
      kabari(data);
    } catch (err) {
      el("ringkasan-pratinjau-kegiatan").textContent = pesanGagal(err);
    }
  });

  // Draf dari bot Telegram ("Ubah di web"): dialog kegiatan dibuka dengan isian hasil bacaan
  const isianDraf = document.getElementById("isian-draf");
  if (isianDraf) {
    const draf = JSON.parse(isianDraf.textContent);
    if (draf.jenis === "kegiatan") buka(draf.isi, {});
  }
})();
