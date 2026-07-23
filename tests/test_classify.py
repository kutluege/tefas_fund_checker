"""Sınıflandırma, kurucu çıkarımı ve kara liste eşleştirme sınır durumları.

ADIM 3 şüpheli bölge 3-4: _norm Türkçe dönüşümü, _blacklisted kök eşleşmesi
(yanlış pozitif/negatifler) ve extract_founder'ın PORTFÖY kalıbına uymayan
unvanlardaki tutarlılığı.
"""
from __future__ import annotations

from src.classify import _norm, classify_fund, extract_founder, match_norm, tax_rate
from src.screen import _blacklisted

BLACKLIST = ["TERA PORTFÖY", "PARDUS PORTFÖY", "HEDEF PORTFÖY",
             "INVEO PORTFÖY", "BEYLERBEYİ PORTFÖY"]
PREFERRED = ["ZİRAAT PORTFÖY", "AK PORTFÖY", "GARANTİ PORTFÖY",
             "İŞ PORTFÖY", "YAPI KREDİ PORTFÖY", "QNB PORTFÖY"]
CFG_TAX = {"default_rate": 0.175, "hisse_yogun_rate": 0.0}


# --- _norm / match_norm -----------------------------------------------------

def test_norm_turkce_buyuk_harf():
    assert _norm("istanbul portföy") == "İSTANBUL PORTFÖY"   # i → İ
    assert _norm("ışık menkul") == "IŞIK MENKUL"             # ı → I
    assert _norm("hisse senedi yoğun") == "HİSSE SENEDİ YOĞUN"
    assert _norm(None) == ""
    assert _norm(12.5) == ""


def test_match_norm_i_birlestirme():
    assert match_norm("İNVEO") == match_norm("Inveo") == match_norm("INVEO")
    assert match_norm("İŞ PORTFÖY") == match_norm("iş portföy")


# --- kara liste / bonus eşleştirme -------------------------------------------

def test_kara_liste_gercek_girdiler():
    for f in ("TERA PORTFÖY", "PARDUS PORTFÖY", "HEDEF PORTFÖY", "BEYLERBEYİ PORTFÖY"):
        assert _blacklisted(f, BLACKLIST), f


def test_kara_liste_i_yazim_farki():
    """Config 'INVEO' (ASCII I) yazsa da TEFAS 'İNVEO' unvanı elenmeli."""
    assert _blacklisted("İNVEO PORTFÖY", BLACKLIST)
    assert _blacklisted("INVEO PORTFÖY", BLACKLIST)


def test_kara_liste_masum_kurucu_yanlis_pozitif_yok():
    """'HEDEF' kökü 'HEDEFİM PORTFÖY' gibi masum adları karalamamalı."""
    assert not _blacklisted("HEDEFİM PORTFÖY", BLACKLIST)
    assert not _blacklisted("TERAPİA PORTFÖY", BLACKLIST)
    assert not _blacklisted("İSTANBUL PORTFÖY", BLACKLIST)
    assert not _blacklisted("", BLACKLIST)
    assert not _blacklisted("TERA PORTFÖY", [])


def test_bonus_listesi_substring_bonusu_vermez():
    """'AK' kökü 'OYAK PORTFÖY'e büyük-6 bonusu vermemeli."""
    assert not _blacklisted("OYAK PORTFÖY", PREFERRED)
    assert not _blacklisted("ATAK PORTFÖY", PREFERRED)
    assert _blacklisted("AK PORTFÖY", PREFERRED)
    assert _blacklisted("YAPI KREDİ PORTFÖY", PREFERRED)
    assert _blacklisted("İŞ PORTFÖY", PREFERRED)


# --- extract_founder ----------------------------------------------------------

def test_extract_founder_portfoy_kalibi():
    assert extract_founder("GARANTİ PORTFÖY BİRİNCİ SERBEST (DÖVİZ) FON") == "GARANTİ PORTFÖY"
    assert extract_founder("QNB FİNANS PORTFÖY DOLAR BYF") == "QNB FİNANS PORTFÖY"
    assert extract_founder("ak portföy eurobond fonu") == "AK PORTFÖY"


def test_extract_founder_kaliba_uymayan_unvanlar():
    """Aracı kurum/BYF gibi 'PORTFÖY' içermeyen unvanlarda tutarlı davranış:
    ilk iki kelime, istisna fırlatmadan, her zaman str."""
    assert extract_founder("TACİRLER YATIRIM MENKUL DEĞERLER A.Ş. HİSSE FONU") == "TACİRLER YATIRIM"
    assert extract_founder("ZİRAAT BANKASI ÖZEL FON") == "ZİRAAT BANKASI"
    assert extract_founder("TEKFON") == "TEKFON"
    assert extract_founder("") == ""
    assert extract_founder(None) == ""


# --- classify_fund ------------------------------------------------------------

def test_classify_unvan_sinyalleri():
    assert classify_fund("AK PORTFÖY HİSSE SENEDİ FONU (HİSSE SENEDİ YOĞUN FON)") == "hisse_yogun"
    assert classify_fund("GARANTİ PORTFÖY BİRİNCİ SERBEST (DÖVİZ) FON") == "serbest_doviz"
    assert classify_fund("İSTANBUL PORTFÖY HİSSE SENEDİ SERBEST FON") == "serbest_hisse"
    assert classify_fund("X PORTFÖY SERBEST FON") == "serbest_diger"
    assert classify_fund("AK PORTFÖY EUROBOND BORÇLANMA ARAÇLARI FONU") == "eurobond"
    assert classify_fund("İŞ PORTFÖY ALTIN FONU") == "kiymetli_maden"
    assert classify_fund("ZİRAAT PORTFÖY YABANCI HİSSE SENEDİ FONU") == "yabanci_hisse"
    assert classify_fund("Y PORTFÖY HİSSE SENEDİ FONU") == "hisse"
    assert classify_fund("Z PORTFÖY PARA PİYASASI FONU") == "para_piyasasi"
    assert classify_fund("W PORTFÖY TUHAF ŞEYLER FONU") == "diger"


def test_classify_dagilim_sinyali():
    """Unvan belirsizse portföy dağılımı alt türü belirlemeli."""
    assert classify_fund("A PORTFÖY İKİNCİ SERBEST FON",
                         {"eurobond_pct": 70, "stock_pct": 5}) == "serbest_doviz"
    assert classify_fund("B PORTFÖY ÜÇÜNCÜ SERBEST FON",
                         {"stock_pct": 80}) == "serbest_hisse"
    assert classify_fund("C PORTFÖY BİR FON", {"precious_metals_pct": 75}) == "kiymetli_maden"
    # NaN/None değerler istisna fırlatmamalı
    assert classify_fund("D PORTFÖY SERBEST FON",
                         {"stock_pct": None, "eurobond_pct": float("nan")}) == "serbest_diger"


# --- tax_rate -------------------------------------------------------------------

def test_stopaj_unvandan():
    assert tax_rate("AK PORTFÖY HİSSE FONU (HİSSE SENEDİ YOĞUN FON)", CFG_TAX) == 0.0
    assert tax_rate("ak portföy hisse fonu (hisse senedi yoğun fon)", CFG_TAX) == 0.0
    assert tax_rate("GARANTİ PORTFÖY EUROBOND FONU", CFG_TAX) == 0.175
