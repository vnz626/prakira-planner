"""Titik masuk aplikasi Flask Prakira.

Jalankan dengan:      flask run
Siapkan database:     flask init-db   (menjalankan semua migrasi + membuat profil default)
Perubahan skema:      flask db migrate -m "pesan"  lalu  flask db upgrade
"""

import click
from flask import Flask, jsonify, request
from flask_migrate import Migrate

from config import Config
from models import DEFAULT_USER_ID, Profil, db

# render_as_batch: SQLite tidak bisa ALTER/DROP kolom langsung, jadi Alembic
# membuat ulang tabelnya (mode batch) saat skema berubah.
migrate = Migrate(render_as_batch=True)


def create_app(config_class=Config):
    """Membuat dan mengonfigurasi instance Flask (application factory)."""
    app = Flask(__name__)
    app.config.from_object(config_class)

    # Hubungkan SQLAlchemy dan Flask-Migrate ke aplikasi
    db.init_app(app)

    # Upload melebihi MAX_CONTENT_LENGTH: balas dengan pesan yang jelas
    @app.errorhandler(413)
    def terlalu_besar(_):
        pesan = "File terlalu besar (maksimal 10 MB)."
        if request.path.startswith("/api/"):
            return jsonify({"error": pesan}), 413
        return pesan, 413
    migrate.init_app(app, db)

    # Daftarkan blueprint halaman dan API
    from routes.api import api_bp
    from routes.bot_api import bot_api_bp
    from routes.main import main_bp
    from routes.profil import profil_bp
    from routes.rencana import rencana_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(rencana_bp)
    app.register_blueprint(profil_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(bot_api_bp)

    @app.context_processor
    def konteks_kegiatan():
        # Pilihan kategori/tingkat untuk dialog Kegiatan (dipakai di Beranda, Rencana, dan Profil)
        from services import kegiatan as layanan_kegiatan
        from services import waktu

        hari_ini = waktu.hari_ini()
        return {
            "kategori_semua": layanan_kegiatan.KATEGORI,
            "kategori_kegiatan": {k: layanan_kegiatan.KATEGORI[k] for k in layanan_kegiatan.KATEGORI_KEGIATAN},
            "tingkat_kegiatan": layanan_kegiatan.TINGKAT,
            "opsi_kategori_kegiatan": {k: layanan_kegiatan.KATEGORI[k]["nama"] for k in layanan_kegiatan.KATEGORI_KEGIATAN},
            "opsi_tingkat_kegiatan": {k: k.capitalize() for k in layanan_kegiatan.TINGKAT},
            "nama_hari_semua": layanan_kegiatan.NAMA_HARI,
            "akhir_semester_default": layanan_kegiatan.akhir_semester(hari_ini).isoformat(),
            "hari_ini_iso": hari_ini.isoformat(),
        }

    register_commands(app)
    return app


def register_commands(app):
    """Mendaftarkan perintah CLI tambahan untuk `flask`."""

    @app.cli.command("init-db")
    def init_db():
        """Menjalankan semua migrasi (flask db upgrade) dan membuat profil default."""
        from flask_migrate import upgrade

        upgrade()

        # Mode pribadi: pastikan profil satu-satunya (id = 1) sudah ada
        if db.session.get(Profil, DEFAULT_USER_ID) is None:
            db.session.add(Profil(id=DEFAULT_USER_ID))
            db.session.commit()
            click.echo("Profil default dibuat.")

        click.echo("Database siap: " + app.config["SQLALCHEMY_DATABASE_URI"])

    @app.cli.command("bandingkan-penjadwal")
    def bandingkan_penjadwal():
        """Mencetak perbandingan penjadwal greedy dan CP-SAT (tidak mengubah rencana tersimpan)."""
        from services.penjadwal import bandingkan

        data = bandingkan()
        if not data["jumlah_tugas"]:
            click.echo("Tidak ada deadline aktif yang masih perlu dijadwalkan.")
            return
        click.echo(f"{data['jumlah_tugas']} deadline, {data['jumlah_hari']} hari\n")
        baris = [("Beban puncak (% hari terberat)", "beban_puncak"), ("Jumlah hari Penuh (> 85%)", "hari_penuh"),
                 ("Deadline kurang waktu", "kurang"), ("Rata-rata jarak sesi terakhir (hari)", "jarak_sesi_terakhir"),
                 ("Waktu komputasi (ms)", "waktu_ms")]
        kolom = [("Tanpa rencana", "tanpa_rencana"), ("Greedy", "greedy"), ("CP-SAT", "cpsat")]
        click.echo("Metrik".ljust(40) + "".join(n.rjust(15) for n, _ in kolom))
        for label, kunci in baris:
            nilai = [data["hasil"][k][kunci] for _, k in kolom]
            click.echo(label.ljust(40) + "".join(("-" if v is None else str(v)).rjust(15) for v in nilai))
        click.echo("\nPersen beban di tabel ini boleh melebihi 100 supaya perbedaannya terlihat.")
        if data["hasil"]["cpsat"]["metode"] != "cpsat":
            click.echo("PERHATIAN: CP-SAT gagal; kolom CP-SAT berisi hasil greedy.")

    @app.cli.command("sebaran-beban")
    @click.option("--hari", default=28, show_default=True, help="Jumlah hari ke depan.")
    def sebaran_beban(hari):
        """Mencetak jumlah hari per level beban, rata-rata persen, dan 3 hari terberat (kalibrasi)."""
        from services import beban

        daftar = beban.prakiraan_beban(jumlah_hari=hari)["hari"]
        kelompok = {"Hari kuliah": [h for h in daftar if h["komponen"]["jam_kuliah"]],
                    "Tanpa kuliah": [h for h in daftar if not h["komponen"]["jam_kuliah"]]}
        level = [(kunci, nama) for _, kunci, nama in beban.LEVEL]
        click.echo(f"Sebaran beban {hari} hari ke depan (jam aktif {beban.angka(daftar[0]['jam_aktif'])} jam)\n")
        click.echo("".ljust(16) + "".join(n.rjust(10) for _, n in level) + "Total".rjust(8) + "Rata-rata".rjust(12))
        for label, isi in [*kelompok.items(), ("Semua", daftar)]:
            jumlah = [sum(1 for h in isi if h["level"] == k) for k, _ in level]
            rata = f"{sum(h['persen'] for h in isi) / len(isi):.0f}%" if isi else "-"
            click.echo(label.ljust(16) + "".join(str(x).rjust(10) for x in jumlah) + str(len(isi)).rjust(8)
                       + rata.rjust(12))
        click.echo("\n3 hari terberat:")
        for h in sorted(daftar, key=lambda h: -h["persen"])[:3]:
            catatan = f" {h['catatan']}" if h["catatan"] else ""
            click.echo(f"  {h['tanggal']} {h['hari']:<7} {h['persen']:>4}%  {h['level_nama']:<7} {h['alasan']}{catatan}")

    @app.cli.command("rapikan-jadwal")
    @click.option("--ya", is_flag=True, help="Simpan tanpa bertanya.")
    def rapikan_jadwal(ya):
        """Merapikan nama matkul (huruf kapital semua) dan ruang yang sudah tersimpan.

        Menampilkan pratinjau lama -> baru dulu, lalu meminta konfirmasi. Tidak ada baris yang dihapus.
        """
        from services.jadwal import NAMA_HARI, usulan_rapikan

        usulan = usulan_rapikan()
        if not usulan:
            click.echo("Semua nama mata kuliah dan ruang sudah rapi.")
            return
        for j, matkul, ruang in usulan:
            click.echo(f"{NAMA_HARI[j.hari]} {j.jam_mulai.strftime('%H.%M')} ({j.semester or 'Tanpa nama'})")
            if matkul != j.matkul:
                click.echo(f"  matkul: {j.matkul}  ->  {matkul}")
            if ruang != j.ruang:
                click.echo(f"  ruang : {j.ruang}  ->  {ruang}")
        if not ya and not click.confirm(f"Simpan {len(usulan)} perubahan?", default=False):
            click.echo("Dibatalkan, tidak ada yang diubah.")
            return
        for j, matkul, ruang in usulan:
            j.matkul, j.ruang = matkul, ruang
        db.session.commit()
        click.echo(f"{len(usulan)} baris jadwal dirapikan.")

    @app.cli.command("hitung-sentimen")
    def hitung_sentimen():
        """Menghitung ulang skor sentimen semua catatan yang punya cerita."""
        from models import CatatanHarian
        from services.sentimen import skor_sentimen

        jumlah = 0
        for catatan in CatatanHarian.query.filter(CatatanHarian.cerita.isnot(None)):
            catatan.sentimen = skor_sentimen(catatan.cerita)
            jumlah += 1
        db.session.commit()
        click.echo(f"Sentimen {jumlah} catatan dihitung ulang.")


app = create_app()


if __name__ == "__main__":
    app.run(debug=True)
