from pathlib import Path

# Daftar komoditas acuan. Nama tampilan bersifat baku; alias digunakan
# hanya untuk mencocokkan nama file yang diunggah.
KOMODITAS_RESMI = [
    {"id": "beras", "nama": "Beras", "satuan": "kg", "alias": ["beras"]},
    {"id": "gula_pasir", "nama": "Gula Pasir", "satuan": "kg", "alias": ["gula_pasir", "gulapasir", "gula"]},
    {"id": "minyak_goreng", "nama": "Minyak Goreng", "satuan": "liter", "alias": ["minyak_goreng", "minyakgoreng", "minyak"]},
    {"id": "daging_sapi", "nama": "Daging Sapi", "satuan": "kg", "alias": ["daging_sapi", "dagingsapi"]},
    {"id": "daging_ayam", "nama": "Daging Ayam", "satuan": "kg", "alias": ["daging_ayam", "dagingayam"]},
    {"id": "telur_ayam", "nama": "Telur Ayam", "satuan": "kg", "alias": ["telur_ayam", "telurayam", "telur"]},
    {"id": "bawang_merah", "nama": "Bawang Merah", "satuan": "kg", "alias": ["bawang_merah", "bawangmerah"]},
    {"id": "bawang_putih", "nama": "Bawang Putih", "satuan": "kg", "alias": ["bawang_putih", "bawangputih"]},
    {"id": "cabai_merah", "nama": "Cabai Merah", "satuan": "kg", "alias": ["cabai_merah", "cabe_merah", "cabai", "cabe"]},
    {"id": "cabai_rawit", "nama": "Cabai Rawit", "satuan": "kg", "alias": ["cabai_rawit", "cabe_rawit"]},
    {"id": "tepung_terigu", "nama": "Tepung Terigu", "satuan": "kg", "alias": ["tepung_terigu", "tepungterigu", "terigu"]},
    {"id": "jagung", "nama": "Jagung", "satuan": "kg", "alias": ["jagung", "jagung_pipilan"]},
    {"id": "kedelai", "nama": "Kedelai", "satuan": "kg", "alias": ["kedelai"]},
]

KOMODITAS_BY_ID = {item["id"]: item for item in KOMODITAS_RESMI}
D1 = 0.5
D2 = 0.5
INTERVAL_MIN = 20
INTERVAL_MAX = 36
MAX_CONTENT_LENGTH = 10 * 1024 * 1024
MAX_FILES = 11
UPLOAD_DIR = Path(__file__).resolve().parent / "instance" / "uploads"
SECRET_KEY = "ganti-dengan-secret-key-acak-yang-panjang"
