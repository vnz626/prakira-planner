// Dialog impor jadwal: tab sumber, baca foto/PDF atau teks KRS lewat /api/jadwal/parse,
// lalu tabel pratinjau yang bisa diedit (baris meragukan ditandai kuning) sebelum disimpan.
(function () {
  "use strict";

  const NAMA_HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu"];
  const BATAS_FILE = 10 * 1024 * 1024;

  const dialog = document.getElementById("dialog-impor");
  if (!dialog) return;

  function buat(tag, kelas, teks) {
    const el = document.createElement(tag);
    if (kelas) el.className = kelas;
    if (teks !== undefined) el.textContent = teks;
    return el;
  }

  // ---------- Tab ----------
  const tablist = dialog.querySelector('[role="tablist"]');
  const tab = Array.from(tablist.querySelectorAll('[role="tab"]'));
  function pilihTab(t) {
    tab.forEach((x) => {
      const aktif = x === t;
      x.setAttribute("aria-selected", String(aktif));
      document.getElementById(x.getAttribute("aria-controls")).hidden = !aktif;
    });
  }
  tablist.addEventListener("click", (e) => {
    const t = e.target.closest('[role="tab"]');
    if (t) { kembaliKeSumber(); pilihTab(t); }
  });
  tablist.addEventListener("keydown", (e) => {
    const i = tab.indexOf(document.activeElement);
    if (i < 0 || (e.key !== "ArrowRight" && e.key !== "ArrowLeft")) return;
    const j = (i + (e.key === "ArrowRight" ? 1 : tab.length - 1)) % tab.length;
    tab[j].focus();
    kembaliKeSumber();
    pilihTab(tab[j]);
  });
  const bukaTab = (nama) => {
    const t = tablist.querySelector(`[data-tab="${nama}"]`);
    if (t) pilihTab(t);
  };
  dialog.addEventListener("pilih-tab", (e) => bukaTab(e.detail));
  // Dialog yang gagal validasi sudah dibuka ui.js sebelum skrip ini dimuat
  if (dialog.dataset.bukaOtomatis) bukaTab(dialog.dataset.bukaOtomatis);

  // ---------- Pratinjau ----------
  const sumber = document.getElementById("langkah-sumber");
  const form = document.getElementById("form-pratinjau");
  const isi = document.getElementById("isi-pratinjau");
  const daftarPeringatan = document.getElementById("error-pratinjau");
  const ringkasan = document.getElementById("ringkasan-pratinjau");

  function kembaliKeSumber() {
    isi.replaceChildren();
    daftarPeringatan.replaceChildren();
    form.hidden = true;
    sumber.hidden = false;
    dialog.querySelectorAll(".status-impor").forEach((s) => { s.textContent = ""; });
  }

  function field(label, elemen) {
    const l = buat("label", "", label);
    l.appendChild(elemen);
    return l;
  }

  function input(nama, nilai, tipe, ekstra) {
    const el = document.createElement("input");
    el.type = tipe || "text";
    el.name = nama;
    el.value = nilai == null ? "" : nilai;
    Object.assign(el, ekstra || {});
    return el;
  }

  function pilihanHari(hari) {
    const select = document.createElement("select");
    select.name = "hari";
    select.required = true;
    if (hari === null) select.add(new Option("Pilih hari", ""));
    NAMA_HARI.forEach((nama, i) => select.add(new Option(nama, String(i))));
    select.value = hari === null ? "" : String(hari);
    return select;
  }

  function perbaruiJumlah() {
    const n = isi.children.length;
    document.getElementById("teks-simpan-pratinjau").textContent = `Simpan ${n} sesi`;
    if (!n) kembaliKeSumber();
  }

  function tambahBaris(sesi) {
    const baris = buat("div", "baris-pratinjau" + (sesi.peringatan ? " ragu" : ""));
    const atas = buat("div", "lebar-penuh");
    atas.appendChild(field("Mata kuliah", input("matkul", sesi.matkul, "text", { required: true, maxLength: 150 })));
    const buang = buat("button", "tombol-ikon tombol-bahaya");
    buang.type = "button";
    buang.setAttribute("aria-label", "Buang " + (sesi.matkul || "baris ini"));
    buang.appendChild(buat("i", "ti ti-trash ikon"));
    buang.addEventListener("click", () => { baris.remove(); perbaruiJumlah(); });
    atas.appendChild(buang);
    baris.appendChild(atas);
    const hari = field("Hari", pilihanHari(sesi.hari));
    hari.classList.add("label-hari");
    baris.appendChild(hari);
    baris.appendChild(field("Mulai", input("jam_mulai", sesi.jam_mulai, "time", { required: true })));
    baris.appendChild(field("Selesai", input("jam_selesai", sesi.jam_selesai, "time", { required: true })));
    const ruang = field("Ruang", input("ruang", sesi.ruang, "text", { maxLength: 50 }));
    ruang.classList.add("lebar-penuh");
    baris.appendChild(ruang);
    if (sesi.peringatan) baris.appendChild(buat("p", "catatan-ragu lebar-penuh", sesi.peringatan));
    isi.appendChild(baris);
  }

  function tampilkanPratinjau(data) {
    isi.replaceChildren();
    daftarPeringatan.replaceChildren();
    data.jadwal.forEach(tambahBaris);
    const ragu = data.jadwal.filter((s) => s.peringatan).length;
    ringkasan.textContent = `${data.jadwal.length} sesi terbaca${data.cara === "gambar" ? " dari foto" : ""}. ` +
      `Cek dulu sebelum disimpan, hasil baca${data.cara === "gambar" ? " foto" : ""} bisa keliru.` +
      (ragu ? ` ${ragu} baris bertanda kuning perlu dicek.` : "");
    sumber.hidden = true;
    form.hidden = false;
    perbaruiJumlah();
    isi.querySelector("input").focus();
  }

  async function baca(tombol, opsi, pesanTunggu) {
    const status = tombol.parentElement.querySelector(".status-impor");
    tombol.disabled = true;
    const label = tombol.lastChild;
    const teksAsli = label.textContent;
    tombol.classList.add("memuat");
    label.textContent = tombol.id === "tombol-baca-foto" ? "Membaca foto…" : "Membaca teks…";
    status.textContent = pesanTunggu;
    try {
      const respons = await fetch(tombol.dataset.url, Object.assign({ method: "POST" }, opsi));
      const data = await respons.json();
      if (!respons.ok) { status.textContent = data.error || "Gagal membaca jadwal."; return; }
      status.textContent = "";
      tampilkanPratinjau(data);
    } catch (e) {
      status.textContent = "Gagal menghubungi server. Coba lagi ya.";
    } finally {
      tombol.disabled = false;
      tombol.classList.remove("memuat");
      label.textContent = teksAsli;
    }
  }

  // ---------- Foto / PDF ----------
  const berkas = document.getElementById("berkas-krs");
  const gambar = document.getElementById("pratinjau-foto");
  const tombolFoto = document.getElementById("tombol-baca-foto");
  berkas.addEventListener("change", () => {
    if (gambar.src) URL.revokeObjectURL(gambar.src);
    const f = berkas.files[0];
    const bisaTampil = f && f.type.startsWith("image/");
    gambar.hidden = !bisaTampil;
    if (bisaTampil) gambar.src = URL.createObjectURL(f);
    else gambar.removeAttribute("src");
  });
  tombolFoto.addEventListener("click", () => {
    const status = tombolFoto.parentElement.querySelector(".status-impor");
    const f = berkas.files[0];
    if (!f) { status.textContent = "Pilih foto atau PDF KRS dulu."; return; }
    if (f.size > BATAS_FILE) { status.textContent = "File terlalu besar (maksimal 10 MB)."; return; }
    const badan = new FormData();
    badan.append("berkas", f);
    baca(tombolFoto, { body: badan }, "Sedang membaca jadwal, bisa sampai 1 menit...");
  });

  // ---------- Teks ----------
  const tombolTeks = document.getElementById("tombol-parse-krs");
  tombolTeks.addEventListener("click", () => {
    const teks = document.getElementById("teks-krs").value.trim();
    if (!teks) {
      tombolTeks.parentElement.querySelector(".status-impor").textContent = "Tempel teks KRS dulu ya.";
      return;
    }
    baca(tombolTeks, { headers: { "Content-Type": "application/json" }, body: JSON.stringify({ teks }) },
      "Sedang membaca jadwal...");
  });

  document.getElementById("tombol-ulangi").addEventListener("click", kembaliKeSumber);
})();
