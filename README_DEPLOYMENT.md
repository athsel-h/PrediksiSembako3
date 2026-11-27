# Prediksi Harga Sembako — Flask / cPanel

## Fitur implementasi
- Sidebar kiri persisten berisi Dashboard, Data Historis, Prediksi Harga, dan upload multi-file.
- Maksimal 11 CSV dapat diunggah sekaligus; data tiap komoditas disimpan terpisah selama sesi browser.
- Prediksi dilakukan untuk satu komoditas yang dipilih.
- Frekuensi data asli dipertahankan: tidak ada resampling mingguan maupun agregasi otomatis.
- Tanggal prediksi dihitung otomatis dari tanggal historis terakhir menggunakan median selisih hari antarobservasi.
- Mendukung CSV `Tanggal,Harga` dan format lama `Hari;Bulan;Tahun;Harga`.
- Menampilkan tahapan FTS Chen, MAPE, grafik historis-prediksi, dan perubahan harga.

## Daftar komoditas
Daftar nama dan alias berada di `config.py` pada variabel `KOMODITAS_RESMI`. Daftar 11 entri yang terpasang saat ini adalah **daftar awal untuk konfigurasi**, bukan verifikasi terhadap nomenklatur resmi Dinas Perdagangan Kabupaten Minahasa. Sebelum produksi, cocokkan dan sesuaikan 11 nama serta satuan dengan daftar resmi/berkas sumber dari Dinas. Nama file CSV harus memuat nama komoditas atau salah satu alias pada konfigurasi, misalnya `Beras.csv` atau `Cabai_Merah.csv`.

## Format CSV yang diterima
Format dua kolom:
```csv
Tanggal,Harga
01/01/2024,25000
08/01/2024,27000
```

Format empat kolom lama:
```csv
Hari;Bulan;Tahun;Harga
1;Januari;2024;25000
8;Januari;2024;27000
```

Tanggal harus valid, harga harus angka positif, dan tanggal tidak boleh duplikat. Baris invalid dilewati saat parsing; jumlah observasi valid yang dipakai terlihat pada dashboard.

## Penentuan tanggal otomatis
Sistem menghitung selisih hari antar tanggal historis, mengambil mediannya, lalu menambahkan kelipatan selisih tersebut pada tanggal terakhir. Contoh: jika median jarak data adalah 7 hari dan tanggal terakhir 22-01-2024, prediksi pertama diberi tanggal 29-01-2024. Ini adalah inferensi frekuensi dari kalender data, bukan agregasi/resampling data.

## Uji lokal (Windows)
```powershell
py -3.10 -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python app.py
```
Buka `http://127.0.0.1:5000`.

## Deploy cPanel
1. Buat Python application pada fitur Application Manager/Python yang disediakan hosting.
2. Pilih versi Python yang didukung provider.
3. Upload isi folder proyek ke Application root.
4. Install dependensi dari `requirements.txt` pada virtual environment aplikasi.
5. Atur startup file `passenger_wsgi.py` dan entry point `application` bila diminta.
6. Restart aplikasi dan uji halaman, upload, serta prediksi.
7. Aktifkan SSL/AutoSSL pada domain.

Dukungan Application Manager saja belum tentu berarti dukungan Python WSGI/Passenger tersedia. Konfirmasi ke provider jika opsi Python/Passenger tidak muncul.

## Catatan teknis dan validasi
- Implementasi kelas `FuzzyTimeSeriesChen` disalin dari `fuzzy_model.py` Streamlit yang diberikan, dengan tambahan validasi minimum dua observasi. Rumus interval, fuzzifikasi, FLR/FLRG, defuzzifikasi, dan prediksi iteratif tidak sengaja diubah.
- Winsorization dan agregasi mingguan dilepas dari alur aplikasi sesuai keputusan bahwa data dipakai apa adanya.
- Evaluasi MAPE tetap memakai pola in-sample state pada waktu t untuk memprediksi aktual t+1.
- Data sesi disimpan di `instance/uploads/<session-id>`. Atur pembersihan file sesi lama pada hosting bila aplikasi digunakan banyak pengguna.
- `SECRET_KEY` pada `config.py` harus diganti dengan nilai acak yang kuat atau diatur melalui environment variable `FLASK_SECRET_KEY`.
- Chart.js dimuat dari CDN; grafik memerlukan koneksi internet di browser.
- Sebelum produksi, jalankan perbandingan hasil dengan data penelitian yang sama dan verifikasi daftar komoditas resmi.
