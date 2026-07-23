"""SPK bülten tarayıcısı testleri — ağ GEREKTİRMEZ (sahte indeks + sahte PDF metni).

ADIM 3 şüpheli bölge 2: "(eşleşme yok)" kaydı kümülatif new_hits sayacına
bağlıydı; önceki bültende eşleşme varsa sonraki boş bültenler işaretlenmiyor
ve her çalıştırmada yeniden taranıyordu. Ek bulgular: düz .lower() Türkçe
'İ' için birleşik nokta ürettiğinden BÜYÜK HARFLİ metinlerde isim/anahtar
kelime eşleşmeleri kaçıyordu; kök substring araması 'terapi' gibi masum
kelimeleri yakalıyordu.
"""
from __future__ import annotations

import src.redflags as rf
from src import db
from src.redflags import _fold, _scan_text

KEYWORDS = ["idari para cezası", "işlem yasağı", "piyasa bozucu"]


def test_fold_turkce_ve_uzunluk():
    assert _fold("İDARİ PARA CEZASI") == _fold("idari para cezası")
    assert _fold("BEYLERBEYİ") == _fold("Beylerbeyi") == "beylerbeyi"
    assert _fold("INVEO") == _fold("İNVEO") == "inveo"
    # Ofset hizası için katlama uzunluk korumalı olmalı
    for s in ("İDARİ PARA CEZASI", "IŞIK", "Beylerbeyi Portföy", "portföy yönetimi"):
        assert len(_fold(s)) == len(s)
    assert _fold(None) == ""


def test_buyuk_harfli_metinde_eslesme():
    """Bülten metni tamamen büyük harf olsa da isim + anahtar kelime bulunmalı."""
    text = ("SERMAYE PIYASASI KURULU BÜLTENİ ... İNVEO PORTFÖY YÖNETİMİ A.Ş. "
            "HAKKINDA İDARİ PARA CEZASI UYGULANMASINA KARAR VERİLMİŞTİR.")
    hits = _scan_text(text, ["INVEO PORTFÖY"], KEYWORDS)
    assert len(hits) == 1
    name, kw, ctx = hits[0]
    assert name == "INVEO PORTFÖY"
    assert kw == "idari para cezası"
    assert "İNVEO" in ctx, "bağlam kesiti orijinal metinden, doğru ofsetle alınmalı"


def test_karisik_harfli_metinde_eslesme():
    text = "Beylerbeyi Portföy Yönetimi A.Ş. yöneticisi hakkında işlem yasağı getirilmiştir."
    hits = _scan_text(text, ["BEYLERBEYİ PORTFÖY"], KEYWORDS)
    assert len(hits) == 1
    assert hits[0][1] == "işlem yasağı"


def test_kok_tam_kelime_aranir():
    """'TERA' kökü 'terapi' kelimesinin içinde eşleşmemeli (yanlış pozitif)."""
    text = "Fizik terapi merkezleri hakkında düzenleme ... literatür taraması ..."
    assert _scan_text(text, ["TERA PORTFÖY"], KEYWORDS) == []
    # Gerçek isim yine yakalanmalı
    assert len(_scan_text("Tera Portföy hakkında piyasa bozucu işlem",
                          ["TERA PORTFÖY"], KEYWORDS)) == 1


def _fake_env(tmp_path, monkeypatch, texts: dict[str, str]):
    """Sahte bülten ortamı: dosyalar diskte var (indirme yok), metinler sahte."""
    pdf_dir = tmp_path / "pdfs"
    pdf_dir.mkdir()
    for name in texts:
        (pdf_dir / name).write_bytes(b"%PDF-1.4 sahte")
    monkeypatch.setattr(rf, "_find_pdf_links",
                        lambda url: [f"https://spk.gov.tr/x/{n}" for n in sorted(texts)])
    extract_calls: list[str] = []

    def fake_extract(path):
        extract_calls.append(path.name)
        return texts[path.name]

    monkeypatch.setattr(rf, "_extract_text", fake_extract)
    cfg = {"spk": {"index_url": "https://ornek.invalid", "pdf_dir": str(pdf_dir),
                   "keywords": KEYWORDS},
           "blacklist_founders": ["TERA PORTFÖY"], "watchlist_founders": []}
    return cfg, extract_calls


def test_eslesmesiz_bulten_bulten_bazinda_isaretlenir(tmp_path, monkeypatch):
    """Önceki bültende eşleşme olsa da eşleşmesiz bülten 'boş tarandı' almalı."""
    texts = {
        "2026-01.pdf": "Tera Portföy hakkında piyasa bozucu işlem tespit edilmiştir.",
        "2026-02.pdf": "Bu bültende ilgisiz konular yer almaktadır.",
    }
    con = db.connect(str(tmp_path / "t.duckdb"))
    cfg, extract_calls = _fake_env(tmp_path, monkeypatch, texts)

    n = rf.scan_bulletins(con, cfg)
    assert n == 1, "yalnızca ilk bültende gerçek eşleşme var"
    marker = con.execute(
        "SELECT count(*) FROM spk_hits WHERE bulletin = '2026-02.pdf' AND matched_name = ''"
    ).fetchone()[0]
    assert marker == 1, "eşleşmesiz bülten BÜLTEN BAZINDA işaretlenmeli"

    # İkinci çalıştırma: hiçbir bülten yeniden taranmamalı, kayıt sayısı sabit
    before = con.execute("SELECT count(*) FROM spk_hits").fetchone()[0]
    extract_calls.clear()
    rf.scan_bulletins(con, cfg)
    assert extract_calls == [], "taranmış bültenler yeniden taranmamalı"
    after = con.execute("SELECT count(*) FROM spk_hits").fetchone()[0]
    assert after == before, "tekrar çalıştırma mükerrer kayıt üretmemeli"
    con.close()
