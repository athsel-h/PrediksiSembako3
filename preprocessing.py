
import io
import re
import unicodedata
import pandas as pd

from config import KOMODITAS_RESMI


BULAN_ID = {
    "januari": "01",
    "februari": "02",
    "maret": "03",
    "april": "04",
    "mei": "05",
    "juni": "06",
    "juli": "07",
    "agustus": "08",
    "september": "09",
    "oktober": "10",
    "november": "11",
    "desember": "12",
}


def normalisasi_nama(text):
    text = unicodedata.normalize(
        "NFKD", str(text)
    ).encode("ascii", "ignore").decode()

    return re.sub(
        r"[^a-z0-9]+", "_", text.lower()
    ).strip("_")


def deteksi_komoditas(filename):
    stem = normalisasi_nama(
        filename.rsplit(".", 1)[0]
    )

    # Menghapus nomor urut di depan nama file.
    stem = re.sub(r"^\d+_", "", stem)

    for item in KOMODITAS_RESMI:
        aliases = {
            normalisasi_nama(x)
            for x in item["alias"]
        }

        aliases.add(
            normalisasi_nama(item["nama"])
        )

        if stem in aliases:
            return item.copy()

    raise ValueError(
        f"Nama file '{filename}' tidak cocok "
        "dengan daftar komoditas resmi."
    )


def _parse_harga(series):
    """
    Mengubah harga menjadi numerik.
    Mendukung:
    85000
    85.000
    85.000,50
    85000.50
    """

    s = (
        series.astype(str)
        .str.strip()
        .str.replace("Rp", "", regex=False)
        .str.replace(" ", "", regex=False)
    )

    has_comma = s.str.contains(",", regex=False)

    # Format Indonesia: 85.000,50
    s.loc[has_comma] = (
        s.loc[has_comma]
        .str.replace(".", "", regex=False)
        .str.replace(",", ".", regex=False)
    )

    # Format angka dengan pemisah ribuan titik: 85.000
    s.loc[~has_comma] = (
        s.loc[~has_comma]
        .str.replace(
            r"(?<=\d)\.(?=\d{3}(\D|$))",
            "",
            regex=True
        )
    )

    return pd.to_numeric(s, errors="coerce")


def preprocess_data(raw_bytes):
    """
    Membaca beberapa format CSV:

    1. Tanggal,Harga
    2. Hari;Bulan;Tahun;Harga
    3. Format khusus:
       "Tanggal;Harga"
       "01;01;2021;85000"

    Format khusus tersebut adalah format file 1 Cabai.csv.
    """

    if not raw_bytes:
        raise ValueError("File CSV kosong.")

    # Membaca encoding
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw_bytes.decode("latin-1")

    # Menghapus tanda petik yang membungkus seluruh baris
    lines = []

    for line in text.splitlines():
        line = line.strip()

        if not line:
            continue

        if (
            len(line) >= 2
            and line.startswith('"')
            and line.endswith('"')
        ):
            line = line[1:-1].replace('""', '"')

        lines.append(line)

    if not lines:
        raise ValueError("CSV tidak memiliki baris data.")

    # Menentukan delimiter
    first_line = lines[0]

    separator = (
        ";"
        if first_line.count(";") >= first_line.count(",")
        else ","
    )

    header = [
        normalisasi_nama(x.strip())
        for x in first_line.split(separator)
    ]

    # Memisahkan isi baris
    split_rows = [
        line.split(separator)
        for line in lines[1:]
    ]

    # ==================================================
    # FORMAT KHUSUS FILE PENGGUNA
    # Header: Tanggal;Harga
    # Isi: Hari;Bulan;Tahun;Harga
    # ==================================================

    if (
        header == ["tanggal", "harga"]
        and split_rows
        and all(len(row) == 4 for row in split_rows)
    ):

        frame = pd.DataFrame(
            split_rows,
            columns=[
                "Hari",
                "Bulan",
                "Tahun",
                "Harga"
            ]
        )

        hari = frame["Hari"].astype(str).str.strip()

        bulan_raw = (
            frame["Bulan"]
            .astype(str)
            .str.strip()
            .str.lower()
        )

        bulan = bulan_raw.map(BULAN_ID).fillna(bulan_raw)

        tahun = frame["Tahun"].astype(str).str.strip()

        tanggal = pd.to_datetime(
            hari + "-" + bulan + "-" + tahun,
            dayfirst=True,
            errors="coerce"
        )

        harga = _parse_harga(frame["Harga"])

    else:

        # ==============================================
        # FORMAT CSV STANDAR
        # ==============================================

        try:
            raw = pd.read_csv(
                io.StringIO("\n".join(lines)),
                sep=separator,
                dtype=str,
                keep_default_na=False
            )

        except pd.errors.ParserError:
            raw = pd.read_csv(
                io.StringIO("\n".join(lines)),
                sep=separator,
                dtype=str,
                keep_default_na=False,
                engine="python"
            )

        normalized = {
            normalisasi_nama(c): c
            for c in raw.columns
        }

        if (
            "tanggal" in normalized
            and "harga" in normalized
        ):

            tanggal = pd.to_datetime(
                raw[normalized["tanggal"]],
                dayfirst=True,
                errors="coerce"
            )

            harga = _parse_harga(
                raw[normalized["harga"]]
            )

        elif all(
            k in normalized
            for k in ("hari", "bulan", "tahun", "harga")
        ):

            hari = (
                raw[normalized["hari"]]
                .astype(str)
                .str.strip()
            )

            bulan_raw = (
                raw[normalized["bulan"]]
                .astype(str)
                .str.strip()
                .str.lower()
            )

            bulan = bulan_raw.map(BULAN_ID).fillna(bulan_raw)

            tahun = (
                raw[normalized["tahun"]]
                .astype(str)
                .str.strip()
            )

            tanggal = pd.to_datetime(
                hari + "-" + bulan + "-" + tahun,
                dayfirst=True,
                errors="coerce"
            )

            harga = _parse_harga(
                raw[normalized["harga"]]
            )

        else:

            # ==========================================
            # FORMAT CSV TANPA HEADER
            # ==========================================

            raw2 = pd.read_csv(
                io.StringIO("\n".join(lines)),
                sep=separator,
                header=None,
                dtype=str,
                keep_default_na=False,
                engine="python"
            )

            if raw2.shape[1] == 2:

                tanggal = pd.to_datetime(
                    raw2.iloc[:, 0],
                    dayfirst=True,
                    errors="coerce"
                )

                harga = _parse_harga(
                    raw2.iloc[:, 1]
                )

            elif raw2.shape[1] >= 4:

                hari = (
                    raw2.iloc[:, 0]
                    .astype(str)
                    .str.strip()
                )

                bulan_raw = (
                    raw2.iloc[:, 1]
                    .astype(str)
                    .str.strip()
                    .str.lower()
                )

                bulan = bulan_raw.map(BULAN_ID).fillna(bulan_raw)

                tahun = (
                    raw2.iloc[:, 2]
                    .astype(str)
                    .str.strip()
                )

                tanggal = pd.to_datetime(
                    hari + "-" + bulan + "-" + tahun,
                    dayfirst=True,
                    errors="coerce"
                )

                harga = _parse_harga(
                    raw2.iloc[:, 3]
                )

            else:
                raise ValueError(
                    "Format CSV tidak dikenali. "
                    "Gunakan Tanggal,Harga atau "
                    "Hari,Bulan,Tahun,Harga."
                )

    # ==============================================
    # MEMBENTUK DATA AKHIR
    # ==============================================

    result = pd.DataFrame({
        "Tanggal": tanggal,
        "Harga": harga
    })

    invalid = int(
        result.isna().any(axis=1).sum()
    )

    result = (
        result.dropna()
        .sort_values("Tanggal")
        .reset_index(drop=True)
    )

    if result.empty:
        raise ValueError(
            "Tidak ada baris tanggal dan harga yang valid."
        )

    if (result["Harga"] <= 0).any():
        raise ValueError(
            "Harga harus berupa angka positif."
        )

    if result["Tanggal"].duplicated().any():
        duplicates = (
            result.loc[
                result["Tanggal"].duplicated(),
                "Tanggal"
            ]
            .dt.strftime("%d-%m-%Y")
            .tolist()
        )

        raise ValueError(
            "Terdapat tanggal duplikat: "
            + ", ".join(duplicates[:5])
        )

    if len(result) < 2:
        raise ValueError(
            "Minimal diperlukan dua baris data historis."
        )

    result.attrs["invalid_rows"] = invalid

    return result


def inferensi_frekuensi(data):
    """
    Menentukan jarak periode berdasarkan median
    selisih tanggal observasi.

    Tidak melakukan resampling atau agregasi.
    """

    dates = (
        pd.to_datetime(data["Tanggal"])
        .sort_values()
        .drop_duplicates()
    )

    gaps = (
        dates.diff()
        .dropna()
        .dt.days
    )

    gaps = gaps[gaps > 0]

    if gaps.empty:
        raise ValueError(
            "Frekuensi data tidak dapat ditentukan."
        )

    gap_days = max(
        1,
        int(round(float(gaps.median())))
    )

    return {
        "gap_hari": gap_days,
        "label": f"Setiap {gap_days} hari"
    }
