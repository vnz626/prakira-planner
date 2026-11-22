// Halaman Jadwal: pilihan hari (HP), tab di dialog impor, dan alur impor teks KRS
// (teks -> /api/jadwal/parse -> pratinjau yang bisa diedit -> simpan ke /jadwal aksi=krs).
(function () {
  "use strict";

  const NAMA_HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu"];

  function buat(tag, kelas, teks) {
    const el = document.createElement(tag);
    if (kelas) el.className = kelas;
    if (teks !== undefined) el.textContent = teks;
    return el;
  }

  // ---------- Tab umum: [role=tablist] berisi [role=tab][aria-controls] ----------
  function pasangTab(tablist, onPilih) {
    const tab = Array.from(tablist.querySelectorAll('[role="tab"]'));
    function pilih(t) {
      tab.forEach(function (x) {
        const aktif = x === t;
        x.setAttribute("aria-selected", String(aktif));
        const panel = document.getElementById(x.getAttribute("aria-controls"));
        if (panel) panel.hidden = !aktif;
      });
      if (onPilih) onPilih(t);
    }
    tablist.addEventListener("click", function (e) {
      const t = e.target.closest('[role="tab"]');
      if (t) pilih(t);
    });
    // Panah kiri/kanan berpindah tab (pola tab yang aksesibel)
    tablist.addEventListener("keydown", function (e) {
      const i = tab.indexOf(document.activeElement);
      if (i < 0 || (e.key !== "ArrowRight" && e.key !== "ArrowLeft")) return;
      const j = (i + (e.key === "ArrowRight" ? 1 : tab.length - 1)) % tab.length;
      tab[j].focus();
      pilih(tab[j]);
    });
    return pilih;
  }

  // Pilihan hari di HP
  const pilihHari = document.querySelector(".pilih-hari");
  if (pilihHari) {
    pasangTab(pilihHari);
    const aktif = pilihHari.querySelector('[aria-selected="true"]');
    if (aktif) aktif.scrollIntoView({ block: "nearest", inline: "center" });
  }

  // Tab cara impor di dialog
  const dialog = document.getElementById("dialog-impor");
  if (dialog) {
    const tablist = dialog.querySelector('[role="tablist"]');
    const pilihTab = pasangTab(tablist);
    dialog.addEventListener("pilih-tab", function (e) {
      const t = tablist.querySelector('[data-tab="' + e.detail + '"]');
      if (t) pilihTab(t);
    });
  }

  // ---------- Impor teks KRS ----------
  const tombolParse = document.getElementById("tombol-parse-krs");
  if (!tombolParse) return;

  const teks = document.getElementById("teks-krs");
  const status = document.getElementById("status-krs");
  const langkahTempel = document.getElementById("langkah-tempel");
  const form = document.getElementById("form-pratinjau-krs");
  const isi = document.getElementById("isi-pratinjau-krs");
  const daftarError = document.getElementById("error-krs");
  const langkah = Array.from(document.querySelectorAll("#langkah-krs li"));

  function setLangkah(n) {
    langkah.forEach(function (li, i) {
      if (i === n - 1) li.setAttribute("aria-current", "step");
      else li.removeAttribute("aria-current");
    });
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
    NAMA_HARI.forEach(function (nama, i) {
      const opsi = buat("option", "", nama);
      opsi.value = String(i);
      opsi.selected = i === hari;
      select.appendChild(opsi);
    });
    return select;
  }

  // Satu sesi pratinjau = satu kartu kecil yang bisa diedit (nyaman di layar 375 px)
  function tambahBaris(sesi) {
    const baris = buat("div", "baris-pratinjau");
    const atas = buat("div", "lebar-penuh");
    atas.appendChild(field("Mata kuliah", input("matkul", sesi.matkul, "text", { required: true, maxLength: 150 })));
    const buang = buat("button", "tombol-ikon tombol-bahaya");
    buang.type = "button";
    buang.setAttribute("aria-label", "Buang " + sesi.matkul);
    buang.appendChild(buat("i", "ti ti-trash ikon"));
    buang.addEventListener("click", function () {
      baris.remove();
      if (!isi.children.length) ulangi();
    });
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
    isi.appendChild(baris);
  }

  function tampilkanError(errors) {
    daftarError.replaceChildren();
    (errors || []).forEach(function (pesan) {
      const li = buat("li");
      li.appendChild(buat("i", "ti ti-alert-circle ikon"));
      li.appendChild(buat("span", "", "Dilewati: " + pesan));
      daftarError.appendChild(li);
    });
  }

  function ulangi() {
    isi.replaceChildren();
    daftarError.replaceChildren();
    form.hidden = true;
    langkahTempel.hidden = false;
    status.textContent = "";
    setLangkah(1);
    teks.focus();
  }

  tombolParse.addEventListener("click", async function () {
    const nilai = teks.value.trim();
    if (!nilai) {
      status.textContent = "Tempel teks KRS dulu ya.";
      teks.focus();
      return;
    }
    tombolParse.disabled = true;
    status.textContent = "Sedang membaca jadwal...";
    try {
      const respons = await fetch(tombolParse.dataset.url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ teks: nilai }),
      });
      const data = await respons.json();
      if (!respons.ok) {
        status.textContent = data.error || "Gagal membaca jadwal.";
        return;
      }
      isi.replaceChildren();
      data.jadwal.forEach(tambahBaris);
      tampilkanError(data.errors);
      if (data.jadwal.length) {
        langkahTempel.hidden = true;
        form.hidden = false;
        setLangkah(2);
        status.textContent = "";
        isi.querySelector("input").focus();
      } else {
        status.textContent = "Tidak ada jadwal yang terbaca dari teks itu.";
      }
    } catch (e) {
      status.textContent = "Gagal menghubungi server. Coba lagi ya.";
    } finally {
      tombolParse.disabled = false;
    }
  });

  form.addEventListener("submit", function () { setLangkah(3); });
  document.getElementById("tombol-batal-krs").addEventListener("click", ulangi);
})();
