"""Fon unvanından tür sınıflandırması ve kurucu PYŞ çıkarımı.

Birincil sinyal: fon unvanı (TEFAS unvanları standarda yakın).
İkincil sinyal: portföy dağılımı yüzdeleri (serbest fonların alt türünü
ayırmak için — serbest_hisse vs serbest_doviz).

Sınıflar:
  hisse_yogun    : Unvanında "HİSSE SENEDİ YOĞUN" (stopaj %0)
  hisse          : Diğer hisse senedi (şemsiye) fonları
  serbest_hisse  : Serbest fon + hisse ağırlıklı portföy
  serbest_doviz  : Serbest fon + döviz/eurobond ağırlıklı
  serbest_diger  : Diğer serbest fonlar
  eurobond       : Eurobond / dış borçlanma fonları
  kiymetli_maden : Altın / gümüş / kıymetli maden
  yabanci_hisse  : Yabancı hisse / teknoloji fonları
  para_piyasasi, borclanma, katilim, fon_sepeti, degisken, karma, diger
"""
from __future__ import annotations

import re
import unicodedata


def _norm(s: str) -> str:
    """Türkçe büyük harfe ve sadeleşmiş forma normalize eder."""
    if not isinstance(s, str):
        return ""
    s = s.replace("i", "İ").replace("ı", "I").upper()
    return s


def match_norm(s: str) -> str:
    """Liste eşleştirmesi için normalizasyon: _norm + İ→I birleştirmesi.

    TEFAS unvanları ile config listeleri arasında İ/I yazımı tutarsız
    olabilir ("INVEO" vs "İNVEO"); kara liste/bonus eşleşmesi bu yazım
    farkına duyarlı olmamalıdır.
    """
    return _norm(s).replace("İ", "I")


def extract_founder(fund_name: str) -> str:
    """Unvanın başındaki 'X PORTFÖY' kalıbından kurucu PYŞ'yi çıkarır."""
    n = _norm(fund_name)
    m = re.match(r"^(.{1,40}?PORTFÖY)", n)
    if m:
        return m.group(1).strip()
    # PYŞ olmayan kurucular (aracı kurum vb.) için ilk 2 kelime
    return " ".join(n.split()[:2])


def classify_fund(fund_name: str, breakdown: dict | None = None) -> str:
    """Fonu tek bir sınıfa atar. breakdown: son dağılım satırı (opsiyonel)."""
    n = _norm(fund_name)
    bd = breakdown or {}
    stock = float(bd.get("stock_pct") or 0)
    eurob = float(bd.get("eurobond_pct") or 0) + float(
        bd.get("government_external_debt_pct") or 0
    ) + float(bd.get("private_sector_external_debt_pct") or 0)
    fx_dep = float(bd.get("deposit_fx_pct") or 0)
    metals = float(bd.get("precious_metals_pct") or 0) + float(
        bd.get("precious_metals_etf_pct") or 0
    )
    foreign = float(bd.get("foreign_stock_pct") or 0) + float(
        bd.get("foreign_etf_pct") or 0
    )

    if "SERBEST" in n:
        if "HİSSE SENEDİ YOĞUN" in n:
            # TEFAS'ta işlem gören hisse yoğun serbest → vergi açısından ayrı ele alınır
            return "serbest_hisse"
        if any(k in n for k in ("DÖVİZ", "(DÖVİZ)", "EUROBOND")) or (eurob + fx_dep) >= 50:
            return "serbest_doviz"
        if "HİSSE" in n or stock >= 50:
            return "serbest_hisse"
        return "serbest_diger"

    if "HİSSE SENEDİ YOĞUN" in n:
        return "hisse_yogun"
    if any(k in n for k in ("EUROBOND", "DIŞ BORÇLANMA")) or eurob >= 60:
        return "eurobond"
    if any(k in n for k in ("ALTIN", "KIYMETLİ MADEN", "GÜMÜŞ")) or metals >= 60:
        return "kiymetli_maden"
    if ("YABANCI" in n and any(k in n for k in ("HİSSE", "TEKNOLOJİ", "BYF", "FON SEPETİ"))) or foreign >= 60:
        return "yabanci_hisse"
    if "PARA PİYASASI" in n:
        return "para_piyasasi"
    if "BORÇLANMA ARAÇLARI" in n:
        return "borclanma"
    if "KATILIM" in n:
        return "katilim"
    if "FON SEPETİ" in n:
        return "fon_sepeti"
    if "DEĞİŞKEN" in n:
        return "degisken"
    if "KARMA" in n:
        return "karma"
    if "HİSSE" in n:
        return "hisse"
    return "diger"


def tax_rate(fund_name: str, cfg_tax: dict) -> float:
    """Fon unvanına göre stopaj oranı.

    Basitleştirme: evren TEFAS-only olduğundan 'HİSSE SENEDİ YOĞUN' unvanlı
    fonlara %0 uygulanır (serbest olsun olmasın). Alım öncesi fon KIAP/izahname
    üzerinden teyit edilmelidir — özellikle 27.03.2026 sonrası kurallar için.
    """
    n = _norm(fund_name)
    if "HİSSE SENEDİ YOĞUN" in n:
        return float(cfg_tax.get("hisse_yogun_rate", 0.0))
    return float(cfg_tax.get("default_rate", 0.175))
