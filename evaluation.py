import pandas as pd


def hitung_mape(actual, predicted) -> float:
    actual = pd.Series(actual).reset_index(drop=True)
    predicted = pd.Series(predicted).reset_index(drop=True)

    if len(actual) != len(predicted):
        raise ValueError("Panjang data aktual dan prediksi untuk MAPE harus sama.")

    mask = actual != 0
    if not mask.any():
        raise ValueError("MAPE tidak dapat dihitung karena seluruh nilai aktual bernilai nol.")

    return float((abs((actual[mask] - predicted[mask]) / actual[mask]).mean()) * 100)


def kategori_performansi(mape: float) -> str:
    if mape < 10:
        return "Sangat Baik"
    elif mape < 20:
        return "Baik"
    elif mape < 50:
        return "Cukup"
    return "Buruk"


def hitung_insample(model) -> dict:
    fuzzy_series = model.fuzzy_data["Fuzzy"].tolist()
    harga_aktual = model.fuzzy_data["Harga"].tolist()

    in_sample_predictions = []
    for i in range(1, len(fuzzy_series)):
        state = fuzzy_series[i - 1]
        in_sample_predictions.append(model._defuzzifikasi(state))

    aktual_eval = pd.Series(harga_aktual[1:])
    prediksi_eval = pd.Series(in_sample_predictions)
    mape = hitung_mape(aktual_eval, prediksi_eval)

    return {
        "mape": mape,
        "kategori": kategori_performansi(mape),
        "aktual": harga_aktual[1:],
        "prediksi": in_sample_predictions,
    }
