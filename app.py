from datetime import timedelta
from pathlib import Path
from uuid import uuid4
import logging
import os
import re

import pandas as pd
from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.utils import secure_filename

import database
from config import (
    KOMODITAS_RESMI,
    KOMODITAS_BY_ID,
    MAX_CONTENT_LENGTH,
    MAX_FILES,
    SECRET_KEY,
)
from preprocessing import preprocess_data, normalisasi_nama
from fuzzy_model import FuzzyTimeSeriesChen
from evaluation import hitung_insample


# -----------------------------------------------------------------------------
# KONFIGURASI APLIKASI
# -----------------------------------------------------------------------------
app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", SECRET_KEY)
app.config["MAX_CONTENT_LENGTH"] = MAX_CONTENT_LENGTH
logging.basicConfig(level=logging.INFO)

BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"
PENDING_DIR = INSTANCE_DIR / "pending_uploads"
INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
PENDING_DIR.mkdir(parents=True, exist_ok=True)

# Inisialisasi tabel SQLite saat aplikasi dijalankan.
database.init_db()


# -----------------------------------------------------------------------------
# FUNGSI BANTU
# -----------------------------------------------------------------------------
def _detect_commodity(filename):
    """Deteksi nama komoditas berdasarkan nama lengkap, bukan potongan kata.

    Prefix angka pada nama file (misalnya '7 Telur Ayam.csv') diabaikan.
    Pencocokan utuh mencegah 'Telur Ayam' salah dibaca sebagai 'Daging Ayam'.
    """
    stem = normalisasi_nama(Path(filename).stem)
    stem = re.sub(r"^\d+_+", "", stem).strip("_")

    for item in KOMODITAS_RESMI:
        candidates = {
            normalisasi_nama(item.get("id", "")),
            normalisasi_nama(item.get("nama", "")),
        }
        candidates.update(
            normalisasi_nama(alias)
            for alias in item.get("alias", [])
            if alias
        )
        candidates.discard("")
        if stem in candidates:
            return item.copy()

    raise ValueError(
        f"Nama file '{filename}' tidak cocok dengan daftar komoditas. "
        "Gunakan nama lengkap, misalnya '7 Telur Ayam.csv' atau '2 Beras.csv'."
    )


def _serialize_df(df):
    """Konversi DataFrame menjadi data yang aman dikirim ke template JSON/Jinja."""
    if df is None or df.empty:
        return []

    records = []
    for row in df.to_dict("records"):
        clean_row = {}
        for key, value in row.items():
            if pd.isna(value):
                clean_row[key] = None
            elif hasattr(value, "strftime"):
                clean_row[key] = value.strftime("%Y-%m-%d")
            elif hasattr(value, "item"):
                clean_row[key] = value.item()
            else:
                clean_row[key] = value
        records.append(clean_row)
    return records


def _normalise_observations(df):
    """Pastikan hasil database memiliki kolom dan urutan data yang konsisten."""
    if df is None:
        return pd.DataFrame(columns=["id", "Tanggal", "Harga"])

    result = df.copy()
    if "Tanggal" not in result.columns or "Harga" not in result.columns:
        raise ValueError(
            "Struktur data SQLite tidak sesuai. Data observasi harus memiliki "
            "kolom Tanggal dan Harga."
        )

    result["Tanggal"] = pd.to_datetime(result["Tanggal"], errors="coerce")
    result["Harga"] = pd.to_numeric(result["Harga"], errors="coerce")
    result = result.dropna(subset=["Tanggal", "Harga"])
    result = result.sort_values("Tanggal").reset_index(drop=True)
    return result


def _base_context(page="dashboard", error=None):
    """Bangun konteks template dari SQLite, bukan dari session/file CSV."""
    catalog = database.list_commodities()
    loaded = []

    for source_item in catalog:
        item = dict(source_item)
        commodity_id = item.get("id")
        df = _normalise_observations(database.get_observations(commodity_id))

        # Samakan nama properti dengan yang digunakan index.html.
        item["name"] = item.get("name") or item.get("nama") or commodity_id
        item["unit"] = item.get("unit") or item.get("satuan") or "kg"
        item["count"] = len(df)
        item["start"] = (
            df["Tanggal"].iloc[0].strftime("%Y-%m-%d") if not df.empty else "-"
        )
        item["end"] = (
            df["Tanggal"].iloc[-1].strftime("%Y-%m-%d") if not df.empty else "-"
        )
        item["latest"] = float(df["Harga"].iloc[-1]) if not df.empty else None
        item["records"] = _serialize_df(df)
        loaded.append(item)

    return {
        "page": page,
        "commodities": KOMODITAS_RESMI,
        "loaded": loaded,
        "error": error,
        "upload_count": len(loaded),
        "max_files": MAX_FILES,
    }


def _render_index(page="dashboard", error=None, status=200, **extra):
    context = _base_context(page, error)
    context.update(extra)
    return render_template("index.html", **context), status


def _pending_uploads():
    """Ambil metadata upload sementara dari session."""
    pending = session.get("pending_uploads", {})
    return pending.copy() if isinstance(pending, dict) else {}


# -----------------------------------------------------------------------------
# DASHBOARD DAN DATA HISTORIS
# -----------------------------------------------------------------------------
@app.route("/", methods=["GET"])
def dashboard():
    page = request.args.get("page", "dashboard")
    if page not in {"dashboard", "historis", "prediksi"}:
        page = "dashboard"

    context = _base_context(page)
    selected_id = request.args.get("komoditas", "")
    context["selected_commodity"] = selected_id

    if page == "historis" and selected_id:
        meta = database.get_commodity(selected_id)
        if meta:
            df = _normalise_observations(database.get_observations(selected_id))
            context["selected_data"] = _serialize_df(df)
            context["selected_name"] = (
                meta.get("name") or meta.get("nama") or selected_id
            )

    return render_template("index.html", **context)


# -----------------------------------------------------------------------------
# UNGGAH CSV
# -----------------------------------------------------------------------------
@app.post("/upload")
def upload():
    files = [
        file for file in request.files.getlist("files")
        if file and file.filename
    ]

    if not files:
        return _render_index("dashboard", "Pilih minimal satu file CSV.")

    if len(files) > MAX_FILES:
        return _render_index(
            "dashboard", f"Maksimal {MAX_FILES} file CSV dapat diunggah."
        )

    successes = []
    errors = []
    conflicts = []
    seen_ids = set()
    pending = _pending_uploads()

    for uploaded_file in files:
        original_name = uploaded_file.filename
        try:
            if not original_name.lower().endswith(".csv"):
                raise ValueError("File harus berformat CSV.")

            commodity = _detect_commodity(original_name)
            commodity_id = commodity["id"]

            if commodity_id in seen_ids:
                raise ValueError(
                    f"Komoditas {commodity['nama']} diunggah lebih dari satu kali."
                )
            seen_ids.add(commodity_id)

            raw = uploaded_file.read()
            data = preprocess_data(raw)
            safe_filename = secure_filename(original_name) or f"{commodity_id}.csv"

            if database.commodity_exists(commodity_id):
                token = uuid4().hex
                pending_path = PENDING_DIR / f"{token}.csv"
                pending_path.write_bytes(raw)

                metadata = {
                    "id": commodity_id,
                    "name": commodity["nama"],
                    "unit": commodity["satuan"],
                    "filename": safe_filename,
                    "rows": len(data),
                }
                pending[token] = metadata
                conflicts.append({"token": token, **metadata})
            else:
                database.save_uploaded_data(
                    commodity, safe_filename, data, mode="replace"
                )
                successes.append(commodity["nama"])

        except Exception as exc:
            app.logger.warning("Upload %s gagal: %s", original_name, exc)
            errors.append(f"{original_name}: {exc}")

    session["pending_uploads"] = pending
    return _render_index(
        "dashboard",
        upload_success=successes,
        upload_errors=errors,
        upload_conflicts=conflicts,
    )


@app.post("/upload/confirm")
def confirm_upload():
    pending = _pending_uploads()
    selected_tokens = [
        token for token in pending
        if f"mode_{token}" in request.form
    ]

    if not selected_tokens:
        flash("Tidak ada pilihan penggabungan atau penggantian data.", "error")
        return redirect(url_for("dashboard", page="dashboard"))

    for token in selected_tokens:
        metadata = pending[token]
        mode = request.form.get(f"mode_{token}")
        pending_path = PENDING_DIR / f"{token}.csv"

        if mode not in {"append", "replace"}:
            flash(f"Pilihan untuk {metadata['name']} tidak valid.", "error")
            continue

        try:
            if not pending_path.is_file():
                raise FileNotFoundError("File sementara tidak ditemukan atau sudah kedaluwarsa.")

            data = preprocess_data(pending_path.read_bytes())
            official_commodity = KOMODITAS_BY_ID.get(metadata["id"])
            if not official_commodity:
                raise ValueError("Komoditas tidak terdaftar pada konfigurasi resmi.")

            result = database.save_uploaded_data(
                official_commodity,
                metadata["filename"],
                data,
                mode=mode,
            )
            total = result.get("after", len(data)) if isinstance(result, dict) else len(data)

            if mode == "replace":
                flash(
                    f"{metadata['name']}: data lama berhasil diganti. Total {total} observasi.",
                    "success",
                )
            else:
                flash(
                    f"{metadata['name']}: data berhasil digabung. Total {total} observasi.",
                    "success",
                )

            pending_path.unlink(missing_ok=True)
            pending.pop(token, None)

        except Exception as exc:
            app.logger.exception("Konfirmasi upload %s gagal", metadata.get("name"))
            flash(f"Gagal memperbarui {metadata['name']}: {exc}", "error")

    session["pending_uploads"] = pending
    return redirect(url_for("dashboard", page="dashboard"))


# -----------------------------------------------------------------------------
# EDIT DAN HAPUS DATA HISTORIS
# -----------------------------------------------------------------------------
@app.post("/historis/<int:observation_id>/edit")
def edit_observation(observation_id):
    commodity_id = request.form.get("komoditas", "")

    try:
        raw_date = request.form.get("tanggal", "").strip()
        raw_price = request.form.get("harga", "").strip().replace(",", ".")
        tanggal = pd.to_datetime(raw_date, errors="raise", dayfirst=False).strftime("%Y-%m-%d")
        harga = float(raw_price)

        if not pd.notna(harga) or harga <= 0:
            raise ValueError("Harga harus berupa angka lebih besar dari nol.")
        if not database.get_commodity(commodity_id):
            raise ValueError("Komoditas tidak ditemukan.")

        database.update_observation(observation_id, tanggal, harga)
        flash("Data historis berhasil diperbarui.", "success")

    except Exception as exc:
        flash(str(exc), "error")

    return redirect(url_for(
        "dashboard", page="historis", komoditas=commodity_id
    ))


@app.post("/historis/<int:observation_id>/hapus")
def remove_observation(observation_id):
    commodity_id = request.form.get("komoditas", "")

    try:
        status = database.delete_observation(observation_id)
        if status == "deleted":
            flash("Observasi berhasil dihapus.", "success")
        elif status == "minimum":
            flash(
                "Minimal dua observasi harus dipertahankan agar FTS Chen dapat dijalankan.",
                "error",
            )
        else:
            flash("Data tidak ditemukan.", "error")
    except Exception as exc:
        app.logger.exception("Penghapusan observasi gagal")
        flash(f"Gagal menghapus data: {exc}", "error")

    return redirect(url_for(
        "dashboard", page="historis", komoditas=commodity_id
    ))


@app.post("/komoditas/<commodity_id>/hapus")
def remove_commodity(commodity_id):
    try:
        commodity = database.get_commodity(commodity_id)
        if not commodity:
            flash("Komoditas tidak ditemukan.", "error")
        elif database.delete_commodity(commodity_id):
            commodity_name = commodity.get("name") or commodity.get("nama") or commodity_id
            flash(f"Seluruh data {commodity_name} berhasil dihapus.", "success")
        else:
            flash("Komoditas tidak ditemukan atau sudah dihapus.", "error")
    except Exception as exc:
        app.logger.exception("Penghapusan komoditas gagal")
        flash(f"Gagal menghapus komoditas: {exc}", "error")

    return redirect(url_for("dashboard", page="historis"))


# -----------------------------------------------------------------------------
# PREDIKSI FUZZY TIME SERIES CHEN
# -----------------------------------------------------------------------------
@app.post("/prediksi")
def predict():
    commodity_id = request.form.get("komoditas", "").strip()

    try:
        meta = database.get_commodity(commodity_id)
        if not meta:
            raise ValueError("Pilih komoditas yang sudah memiliki data historis.")

        data = _normalise_observations(database.get_observations(commodity_id))
        if len(data) < 2:
            raise ValueError("Data historis minimal dua periode untuk menjalankan FTS Chen.")

        periods = int(request.form.get("jumlah_periode", "1"))
        if not 1 <= periods <= 30:
            raise ValueError("Jumlah periode prediksi harus antara 1 sampai 30.")

        # Data penelitian menggunakan frekuensi mingguan.
        # Setiap periode prediksi memiliki jarak tetap 7 hari.
        gap_days = 7

        model = FuzzyTimeSeriesChen()
        model.create_intervals(data)
        model.create_flrg(data)
        model.predict(data, periods)
        evaluation = hitung_insample(model)


        last_date = pd.Timestamp(data["Tanggal"].iloc[-1])

        future_dates = [
            last_date + timedelta(days=gap_days * (i + 1))
            for i in range(periods)
        ]

        predictions = model.df_prediksi.copy()
        predictions["Tanggal"] = future_dates
        predictions["Periode"] = [
            f"Periode ke-{index + 1}" for index in range(periods)
        ]

        historical_records = _serialize_df(data)
        prediction_records = _serialize_df(predictions)
        fuzzy_records = _serialize_df(model.fuzzy_data)

        last_price = float(data["Harga"].iloc[-1])
        first_prediction = float(predictions["Harga Prediksi"].iloc[0])
        change_pct = (
            (first_prediction - last_price) / last_price * 100
            if last_price else 0.0
        )

        commodity_name = meta.get("name") or meta.get("nama") or commodity_id
        commodity_unit = meta.get("unit") or meta.get("satuan") or "kg"

        result = {
            "commodity": commodity_name,
            "unit": commodity_unit,
            "frequency": "Mingguan",
            "gap_days": gap_days,
            "historical": historical_records,
            "predictions": prediction_records,
            "universe": model.universe_info,
            "intervals": [
                {
                    "label": model.labels[index],
                    "lower": interval[0],
                    "upper": interval[1],
                }
                for index, interval in enumerate(model.intervals)
            ],
            "fuzzy": fuzzy_records,
            "flr": [
                {"from": antecedent, "to": consequent}
                for antecedent, consequent in model.flr
            ],
            "flrg": [
                {"from": antecedent, "to": ", ".join(consequents)}
                for antecedent, consequents in model.FLRG.items()
            ],
            "mape": round(float(evaluation["mape"]), 2),
            "kategori": evaluation["kategori"],
            "last_price": last_price,
            "first_prediction": first_prediction,
            "last_five": historical_records[-5:],
            "change_pct": round(change_pct, 2),
            "change_status": (
                "naik" if change_pct > 0
                else "turun" if change_pct < 0
                else "tetap"
            ),
        }

        return render_template(
            "result.html", result=result, **_base_context("prediksi")
        )

    except (ValueError, TypeError) as exc:
        return _render_index("prediksi", str(exc), status=400)
    except Exception:
        app.logger.exception("Kesalahan pemrosesan prediksi")
        return _render_index(
            "prediksi",
            "Terjadi kesalahan internal saat memproses prediksi. Periksa log aplikasi.",
            status=500,
        )


# -----------------------------------------------------------------------------
# KOMPATIBILITAS ROUTE HAPUS LAMA
# -----------------------------------------------------------------------------
@app.post("/hapus-data")
def delete_data():
    """Alias untuk form lama; penghapusan tetap dilakukan melalui SQLite."""
    commodity_id = request.form.get("komoditas", "")
    return redirect(url_for("remove_commodity", commodity_id=commodity_id))


# -----------------------------------------------------------------------------
# ERROR HANDLERS
# -----------------------------------------------------------------------------
@app.errorhandler(413)
def too_large(_error):
    return _render_index(
        "dashboard",
        "Ukuran total unggahan melebihi batas 10 MB.",
        status=413,
    )


if __name__ == "__main__":
    app.run(debug=True)
