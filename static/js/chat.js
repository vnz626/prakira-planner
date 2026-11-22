// Chatbot web: gelembung chat, saran cepat, indikator mengetik, dan kotak tulis yang tumbuh.
(function () {
  "use strict";

  const form = document.getElementById("form-chat");
  if (!form) return;

  const input = document.getElementById("input-chat");
  const tombol = document.getElementById("tombol-kirim");
  const daftar = document.getElementById("daftar-chat");

  function buat(tag, kelas, teks) {
    const el = document.createElement(tag);
    if (kelas) el.className = kelas;
    if (teks !== undefined) el.textContent = teks; // textContent: teks tidak dibaca sebagai HTML
    return el;
  }

  function gulirKeBawah(halus) {
    window.scrollTo({ top: document.body.scrollHeight, behavior: halus ? "smooth" : "auto" });
  }

  function jamSekarang() {
    const t = new Date();
    return String(t.getHours()).padStart(2, "0") + "." + String(t.getMinutes()).padStart(2, "0");
  }

  // Pemisah "Hari ini" ditambahkan jika pesan pertama hari ini dikirim dari halaman ini
  function pastikanPemisahHariIni() {
    const pemisah = daftar.querySelectorAll(".pemisah-tanggal");
    const terakhir = pemisah[pemisah.length - 1];
    if (!terakhir || terakhir.textContent !== "Hari ini") daftar.appendChild(buat("div", "pemisah-tanggal", "Hari ini"));
  }

  function tambahPesanSaya(teks) {
    const kosong = document.getElementById("chat-kosong");
    if (kosong) kosong.remove();
    pastikanPemisahHariIni();
    const baris = buat("div", "pesan-chat dari-saya pesan-baru");
    baris.appendChild(buat("div", "gelembung-chat", teks));
    baris.appendChild(buat("span", "waktu-chat", jamSekarang()));
    daftar.appendChild(baris);
  }

  function tambahPesanBot() {
    const baris = buat("div", "pesan-chat dari-bot pesan-baru");
    const avatar = buat("span", "avatar avatar-kecil");
    avatar.setAttribute("aria-hidden", "true");
    avatar.appendChild(buat("i", "ti ti-cloud"));
    const gelembung = buat("div", "gelembung-chat");
    const titik = buat("span", "mengetik");
    titik.setAttribute("aria-label", "SKSehat sedang mengetik");
    titik.append(buat("span"), buat("span"), buat("span"));
    gelembung.appendChild(titik);
    gelembung.classList.add("menunggu");
    baris.append(avatar, gelembung);
    daftar.appendChild(baris);
    return gelembung;
  }

  // Kotak tulis tumbuh mengikuti isi (maksimal diatur CSS)
  function sesuaikanTinggi() {
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 160) + "px";
  }

  async function kirim(pesan) {
    tambahPesanSaya(pesan);
    const gelembung = tambahPesanBot();
    gulirKeBawah(true);
    tombol.disabled = true;
    try {
      const respons = await fetch(form.dataset.url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pesan: pesan }),
      });
      const data = await respons.json();
      gelembung.textContent = respons.ok ? data.balasan : (data.error || "Ada yang salah, coba lagi ya.");
    } catch (e) {
      gelembung.textContent = "Gagal menghubungi server. Coba lagi ya.";
    } finally {
      gelembung.classList.remove("menunggu");
      tombol.disabled = false;
      input.focus();
      gulirKeBawah(true);
    }
  }

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    const pesan = input.value.trim();
    if (!pesan || tombol.disabled) return;
    input.value = "";
    sesuaikanTinggi();
    kirim(pesan);
  });

  // Enter = kirim, Shift+Enter = baris baru
  input.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      form.requestSubmit();
    }
  });
  input.addEventListener("input", sesuaikanTinggi);

  // Saran cepat: yang berakhiran spasi diisi ke kotak tulis (perlu dilengkapi), sisanya langsung dikirim
  document.getElementById("saran-cepat").addEventListener("click", function (e) {
    const b = e.target.closest("[data-saran]");
    if (!b || tombol.disabled) return;
    const teks = b.dataset.saran;
    if (teks.endsWith(" ")) {
      input.value = teks;
      input.focus();
      input.setSelectionRange(teks.length, teks.length);
      sesuaikanTinggi();
    } else {
      kirim(teks);
    }
  });

  gulirKeBawah(false);
})();
