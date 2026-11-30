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
    from routes.main import main_bp
    from routes.profil import profil_bp
    from routes.rencana import rencana_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(rencana_bp)
    app.register_blueprint(profil_bp)
    app.register_blueprint(api_bp)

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
