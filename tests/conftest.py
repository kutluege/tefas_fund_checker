"""pytest ortak ayarları: repo kökünü import yoluna ekler (src paketi için)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
