"""Register a TTF that has the rupee sign (Helvetica does not). Falls back to Helvetica with 'Rs'."""
import os
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

CANDIDATES = [("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"), ("C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/segoeuib.ttf"),
              ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
              ("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf")]
_done = None

def register_fonts():
    global _done
    if _done: return _done
    for reg, bold in CANDIDATES:
        if os.path.exists(reg) and os.path.exists(bold):
            try:
                pdfmetrics.registerFont(TTFont("MS-Base", reg)); pdfmetrics.registerFont(TTFont("MS-Bold", bold)); from reportlab.pdfbase.pdfmetrics import registerFontFamily; registerFontFamily("MS-Base", normal="MS-Base", bold="MS-Bold", italic="MS-Base", boldItalic="MS-Bold"); _done = ("MS-Base", "MS-Bold"); return _done
            except Exception: continue
    _done = ("Helvetica", "Helvetica-Bold"); return _done
