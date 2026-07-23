"""SPK haftalık bülten tarayıcısı.

Akış:
1. spk.gov.tr/spk-bultenleri sayfasındaki PDF bağlantılarını bulur
2. Yeni PDF'leri data/spk_bultenleri/ altına indirir (önbellek — tekrar inmez)
3. pypdf ile metin çıkarır
4. (kara liste + izleme listesi + kısa liste PYŞ'leri) x anahtar kelimeler
   eşleşmelerini spk_hits tablosuna ve rapora yazar

Uyarı: SPK sitesinin HTML yapısı değişebilir; tarayıcı bulamazsa hata mesajı
verir, sessizce geçmez. Nezaket: istekler arasında bekleme, düşük hacim.
"""
from __future__ import annotations

import pathlib
import re
import time
from datetime import datetime

import requests

HEADERS = {"User-Agent": "Mozilla/5.0 (fon-radar; kisisel arastirma; dusuk hacim)"}


def _fold(s: str) -> str:
    """Türkçe'ye uygun, UZUNLUK KORUYAN küçük harf katlaması (eşleştirme için).

    Python'un düz .lower()'ı 'İ' → 'i̇' (i + birleşik nokta) ürettiğinden
    büyük harfli bülten metinlerinde ('İDARİ PARA CEZASI') anahtar kelime ve
    isim eşleşmeleri sessizce kaçıyordu. Burada İ/I/ı/i tek 'i'de birleştirilir;
    her adım 1:1 olduğundan m.start()/m.end() ofsetleri orijinal metinle hizalı
    kalır (bağlam kesitleri doğru yerden alınır).
    """
    if not isinstance(s, str):
        return ""
    return s.replace("İ", "i").replace("I", "ı").lower().replace("ı", "i")


def _scan_text(text: str, names: list[str], keywords: list[str]) -> list[tuple[str, str, str]]:
    """Tek bülten metnini tarar; (isim, anahtar kelime, bağlam) listesi döner.

    Kök TAM KELİME olarak aranır ('TERA' kökü 'terapi' içinde eşleşmez);
    eşleşme çevresindeki ±500 karakterde ilk anahtar kelime not edilir.
    """
    hits: list[tuple[str, str, str]] = []
    low = _fold(text)
    kw_folded = [(k, _fold(k)) for k in keywords]
    for name in names:
        parts = str(name).split()
        if not parts:
            continue
        root = _fold(parts[0])
        pattern = r"(?<!\w)" + re.escape(root) + r"(?!\w)"
        for m in re.finditer(pattern, low):
            ctx = text[max(0, m.start() - 150): m.end() + 250].replace("\n", " ")
            window = low[max(0, m.start() - 500): m.end() + 500]
            kw_hit = next((k for k, kf in kw_folded if kf in window), "")
            hits.append((name, kw_hit, ctx))
    return hits


def _find_pdf_links(index_url: str) -> list[str]:
    r = requests.get(index_url, headers=HEADERS, timeout=60)
    r.raise_for_status()
    links = re.findall(r'href="([^"]+\.pdf)"', r.text, flags=re.IGNORECASE)
    out = []
    for l in links:
        if l.startswith("http"):
            out.append(l)
        else:
            out.append("https://spk.gov.tr" + (l if l.startswith("/") else "/" + l))
    return sorted(set(out))


def _extract_text(pdf_path: pathlib.Path) -> str:
    from pypdf import PdfReader
    try:
        reader = PdfReader(str(pdf_path))
        return "\n".join((p.extract_text() or "") for p in reader.pages)
    except Exception as e:  # noqa: BLE001
        print(f"[spk][UYARI] PDF okunamadı {pdf_path.name}: {e}")
        return ""


def scan_bulletins(con, cfg, extra_names: list[str] | None = None, max_new: int = 30) -> int:
    """Yeni bültenleri indirir ve tarar. extra_names: kısa listeden PYŞ/fon adları."""
    spk = cfg["spk"]
    pdf_dir = pathlib.Path(spk["pdf_dir"])
    pdf_dir.mkdir(parents=True, exist_ok=True)

    names = list(dict.fromkeys(
        cfg.get("blacklist_founders", [])
        + cfg.get("watchlist_founders", [])
        + (extra_names or [])
    ))
    keywords = spk["keywords"]

    try:
        links = _find_pdf_links(spk["index_url"])
    except Exception as e:  # noqa: BLE001
        print(f"[spk][HATA] Bülten indeksi alınamadı: {e}\n"
              "Site yapısı değişmiş olabilir — spk.gov.tr/spk-bultenleri adresini "
              "elle kontrol edin.")
        return 0
    if not links:
        print("[spk][UYARI] İndeks sayfasında PDF bağlantısı bulunamadı — "
              "HTML yapısı değişmiş olabilir.")
        return 0

    new_hits = 0
    downloaded = 0
    for url in links:
        fname = pdf_dir / url.split("/")[-1]
        if not fname.exists():
            if downloaded >= max_new:
                continue
            try:
                r = requests.get(url, headers=HEADERS, timeout=120)
                r.raise_for_status()
                fname.write_bytes(r.content)
                downloaded += 1
                time.sleep(1.5)
            except Exception as e:  # noqa: BLE001
                print(f"[spk][UYARI] İndirilemedi {url}: {e}")
                continue
        # Daha önce taranmış mı?
        seen = con.execute(
            "SELECT count(*) FROM spk_hits WHERE bulletin = ?", [fname.name]
        ).fetchone()[0]
        if seen:
            continue
        text = _extract_text(fname)
        if not text:
            continue
        # Sayaç BÜLTEN BAŞINA tutulur: kümülatif new_hits kullanılsaydı, önceki
        # bir bültende eşleşme bulunduğunda sonraki eşleşmesiz bültenlere
        # "boş tarandı" kaydı düşülmez, o bültenler her çalıştırmada yeniden
        # taranırdı (ADIM 3 şüpheli bölge 2).
        bulletin_hits = _scan_text(text, names, keywords)
        for name, kw_hit, ctx in bulletin_hits:
            con.execute(
                "INSERT INTO spk_hits VALUES (?, ?, ?, ?, ?)",
                [fname.name, name, kw_hit, ctx, datetime.now()],
            )
        new_hits += len(bulletin_hits)
        # İsim eşleşmesi olmasa bile "boş tarandı" kaydı — tekrar taramayı önler
        if not bulletin_hits:
            con.execute(
                "INSERT INTO spk_hits VALUES (?, '', '', '(eşleşme yok)', ?)",
                [fname.name, datetime.now()],
            )
    print(f"[spk] {downloaded} yeni bülten indirildi, {new_hits} isim eşleşmesi bulundu.")
    return new_hits
