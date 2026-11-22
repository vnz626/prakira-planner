"""Titik masuk aplikasi Flask SKSehat.

Jalankan dengan:  flask run
Buat database:    flask init-db   (tambahkan --drop untuk mengosongkan ulang)
"""

import click
from flask import Flask

from config import Config
from models import DEFAULT_USER_ID, Profil, db


def create_app(config_class=Config):
    """Membuat dan mengonfigurasi instance Flask (application factory)."""
    app = Flask(__name__)
    app.config.from_object(config_class)

    # Hubungkan SQLAlchemy ke aplikasi
    db.init_app(app)

    # Daftarkan blueprint halaman dan API
    from routes.api import api_bp
    from routes.main import main_bp
    from routes.profil import profil_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(profil_bp)
    app.register_blueprint(api_bp)

    register_commands(app)
    return app


def register_commands(app):
    """Mendaftarkan perintah CLI tambahan untuk `flask`."""

    @app.cli.command("init-db")
    @click.option("--drop", is_flag=True, help="Hapus semua tabel dan datanya sebelum dibuat ulang.")
    def init_db(drop):
        """Membuat semua tabel di sksehat.db dan profil default."""
        if drop:
            db.drop_all()
            click.echo("Semua tabel lama dihapus.")

        db.create_all()

        # Mode pribadi: pastikan profil satu-satunya (id = 1) sudah ada
        if db.session.get(Profil, DEFAULT_USER_ID) is None:
            db.session.add(Profil(id=DEFAULT_USER_ID))
            db.session.commit()
            click.echo("Profil default dibuat.")

        click.echo("Database siap: " + app.config["SQLALCHEMY_DATABASE_URI"])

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

    @app.cli.command("buat-wrapped")
    @click.option("--minggu", help="Tanggal di minggu yang dimaksud (YYYY-MM-DD). Default: minggu lalu.")
    @click.option("--paksa", is_flag=True, help="Hitung ulang walau sudah tersimpan.")
    def buat_wrapped(minggu, paksa):
        """Membuat SKSehat Wrapped untuk satu minggu (Senin-Minggu)."""
        from datetime import date, datetime, timedelta

        from services import insight

        if minggu:
            tanggal = datetime.strptime(minggu, "%Y-%m-%d").date()
        else:
            tanggal = insight.senin_dari(date.today()) - timedelta(days=7)
        w = insight.buat_wrapped(tanggal, paksa=paksa)
        if w is None:
            click.echo("Tidak ada catatan di minggu itu.")
        else:
            click.echo(f"Wrapped {w.minggu_mulai}:\n{w.narasi}")


app = create_app()


if __name__ == "__main__":
    app.run(debug=True)
