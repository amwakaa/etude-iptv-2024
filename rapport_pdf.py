"""
rapport_pdf.py — Rapport PDF des résultats, aux couleurs du tableau de bord.

Appelé par app.py (bouton « Rapport PDF ») : generer_rapport(...) renvoie le PDF en octets.
Le rapport suit les filtres actifs et la bascule « Résultats redressés » de l'application.

Tout est dessiné avec reportlab (texte et graphiques vectoriels, nets à l'impression) : pas besoin de navigateur
ni de Chrome, donc le rapport se génère aussi une fois l'application en ligne (Streamlit Community Cloud).
Polices : Archivo, Inter et VT323 (Google Fonts, licence SIL Open Font), dans le dossier fonts/.

Test rapide, sans lancer l'application :  python rapport_pdf.py   (écrit rapport_test.pdf)

Organisation du fichier :
    1. Charte (couleurs, polices, format)
    2. Calculs (mêmes règles que l'app, sans Streamlit)
    3. Briques de dessin (texte, cartes, barres, tableaux…)
    4. Les pages
    5. Assemblage du rapport
"""
import re
from datetime import date
from io import BytesIO
from pathlib import Path

import numpy as np
import pandas as pd
from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from scipy.stats import chi2, chi2_contingency

# =============================================================================
# 1. Charte : les couleurs et polices de l'application
# =============================================================================
NUIT = HexColor("#101a22")          # fond de l'app
NUIT_2 = HexColor("#16232d")
CARTE = HexColor("#1c2832")
CADRE = HexColor("#2a3843")
CREME = HexColor("#f2ede4")         # texte clair
GRIS_CLAIR = HexColor("#9fb0ba")    # texte secondaire sur fond sombre
CORAIL = HexColor("#ff8a6b")
CORAIL_FONCE = HexColor("#d9603f")  # corail assez foncé pour du texte sur fond clair
TURQUOISE = HexColor("#7fc8c0")
TURQUOISE_FONCE = HexColor("#3f8f87")
PAPIER = HexColor("#fbf9f5")        # fond des pages de résultats
ENCRE = HexColor("#101a22")         # texte sur fond clair
GRIS = HexColor("#5d6d78")
FILET = HexColor("#e4ded3")
PISTE = HexColor("#efe9df")
LECTURE_FOND = HexColor("#f6efe6")
INFO_FOND = HexColor("#e9f4f2")
COULEURS_PARTS = [CORAIL, TURQUOISE, HexColor("#f1d38d"), HexColor("#8fa6c9"), HexColor("#c9a0d6"),
                  HexColor("#b3c4cd"), HexColor("#e7b7a6")]

POLICES = Path(__file__).resolve().parent / "fonts"
pdfmetrics.registerFont(TTFont("Titre", POLICES / "Archivo-ExtraBold.ttf"))
pdfmetrics.registerFont(TTFont("Texte", POLICES / "Inter-Regular.ttf"))
pdfmetrics.registerFont(TTFont("Gras", POLICES / "Inter-SemiBold.ttf"))
pdfmetrics.registerFont(TTFont("Ecran", POLICES / "VT323-Regular.ttf"))

L, H = A4                     # 210 x 297 mm
MARGE = 18 * mm
LARGEUR = L - 2 * MARGE
HAUT_CONTENU = H - 42 * mm    # première ligne utile sous le bandeau des pages de résultats
RESIDUELS = ("Autres", "Aucun", "Je ne m")

# Sources (liens cliquables dans le PDF)
URL_DONNEES = "https://www.data.gouv.fr/datasets/consommation-illicite-de-contenus-audiovisuels-en-iptv-2024"
URL_RAPPORT = "https://www.arcom.fr/sites/default/files/2024-11/Arcom-Consommation-audiovisuelle-illicite-en-IPTV-2024_0.pdf"


# =============================================================================
# 2. Calculs (mêmes règles que dans app.py)
# =============================================================================
def fr(x, decimales=0):
    """12.5 -> « 12,5 »."""
    return f"{x:.{decimales}f}".replace(".", ",")


class Stats:
    """Regroupe les calculs pour un jeu de répondants, pondérés (redresse=True) ou non."""

    def __init__(self, d, dico, redresse):
        self.d, self.redresse = d, redresse
        self.libelle = dict(zip(dico["colonne"], dico["libelle"]))
        self.dico = dico

    def w(self, d=None):
        d = self.d if d is None else d
        return d["poids"] if self.redresse else pd.Series(1.0, index=d.index)

    def pct_oui(self, col, d=None):
        d = self.d if d is None else d
        sous = d[d[col].notna()]
        w = self.w(sous)
        return w[sous[col].astype(bool)].sum() / w.sum() * 100 if len(sous) else np.nan

    def part(self, masque):
        """% pondéré des répondants pour lesquels `masque` est vrai."""
        w = self.w()
        return w[masque].sum() / w.sum() * 100 if len(self.d) else np.nan

    def moyenne(self, col, d=None):
        d = self.d if d is None else d
        sous = d[d[col].notna()]
        return np.average(sous[col], weights=self.w(sous)) if len(sous) else np.nan

    def repartition(self, col, ordre=None):
        sous = self.d[self.d[col].notna()]
        w = self.w(sous)
        pct = w.groupby(sous[col]).sum() / w.sum() * 100
        ordre = [m for m in (ordre or sorted(pct.index)) if m in pct.index]
        return pd.DataFrame({"libelle": ordre, "pct": pct.reindex(ordre).values})

    def items(self, groupe, garder_residuels=False):
        cols = self.dico.loc[self.dico["groupe"] == groupe, "colonne"].tolist()
        return cols if garder_residuels else [c for c in cols if not str(self.libelle[c]).startswith(RESIDUELS)]

    def classement(self, cols, d=None):
        t = pd.DataFrame({"colonne": cols, "libelle": [self.libelle[c] for c in cols],
                          "pct": [self.pct_oui(c, d) for c in cols]})
        return t.sort_values("pct", ascending=False).reset_index(drop=True)

    def taille_efficace(self):
        w = self.w()
        return w.sum() ** 2 / (w ** 2).sum() if len(self.d) else 0

    def marge_erreur(self):
        n = self.taille_efficace()
        return 1.96 * np.sqrt(50 * 50 / n) if n else np.nan


def p_khi2_prudent(d, item, profil):
    """Probabilité du khi² corrigée de l'effet des poids (même calcul que la page Motivations de l'app)."""
    sous = d[[item, profil, "poids"]].dropna()
    tableau = pd.crosstab(sous[profil], sous[item].astype(bool))
    if tableau.shape[0] < 2 or tableau.shape[1] < 2:
        return np.nan
    stat, _, ddl, _ = chi2_contingency(tableau)
    n_eff = sous["poids"].sum() ** 2 / (sous["poids"] ** 2).sum()
    return chi2.sf(stat / (len(sous) / n_eff), ddl)


# =============================================================================
# 3. Briques de dessin
# =============================================================================
def _segments(texte):
    """Un texte simple, ou une liste [(morceau, police), …] pour mélanger gras et normal."""
    return [(texte, "Texte")] if isinstance(texte, str) else texte


def insecables(texte):
    """Espaces insécables du français : « 33 % » et les guillemets ne sont jamais coupés en fin de ligne."""
    return texte.replace(" %", "\u00a0%").replace("« ", "«\u00a0").replace(" »", "\u00a0»").replace(" ?", "\u00a0?")


def _lignes(segments, largeur, taille):
    """Découpe un texte (éventuellement mi-gras) en lignes de mots [(mot, police), …] tenant dans `largeur`."""
    mots = [(m, police) for morceau, police in _segments(segments)
            for m in re.split(r"[ \n]+", insecables(morceau)) if m]
    lignes, ligne, x = [], [], 0
    for mot, police in mots:
        w = pdfmetrics.stringWidth(mot, police, taille)
        espace = pdfmetrics.stringWidth(" ", "Texte", taille) if ligne else 0
        if ligne and x + espace + w > largeur:
            lignes.append(ligne)
            ligne, x = [], 0
            espace = 0
        ligne.append((mot, police))
        x += espace + w
    return lignes + ([ligne] if ligne else [])


def ecrire(c, texte, x, y, largeur, taille=9.5, couleur=ENCRE, interligne=1.45, max_lignes=None):
    """Écrit un paragraphe avec retour à la ligne ; renvoie la position y sous le texte."""
    lignes = _lignes(texte, largeur, taille)
    if max_lignes and len(lignes) > max_lignes:
        lignes = lignes[:max_lignes]
        mot, police = lignes[-1][-1]
        lignes[-1][-1] = (mot.rstrip(",.;:") + "…", police)
    c.setFillColor(couleur)
    for ligne in lignes:
        xx = x
        for mot, police in ligne:
            c.setFont(police, taille)
            c.drawString(xx, y, mot)
            xx += pdfmetrics.stringWidth(mot + " ", police, taille)
        y -= taille * interligne
    return y


def hauteur_texte(texte, largeur, taille=9.5, interligne=1.45, max_lignes=None):
    n = len(_lignes(texte, largeur, taille))
    return min(n, max_lignes or n) * taille * interligne


def fond_page(c, couleur=PAPIER):
    c.setFillColor(couleur)
    c.rect(0, 0, L, H, stroke=0, fill=1)


def entete(c, chaine, titre, perimetre):
    """Bandeau des pages de résultats : numéro de chaîne façon écran, titre, périmètre."""
    fond_page(c)
    c.setFillColor(NUIT)
    c.rect(0, H - 28 * mm, L, 28 * mm, stroke=0, fill=1)
    c.setFillColor(CORAIL)
    c.rect(0, H - 29 * mm, L, 1 * mm, stroke=0, fill=1)
    c.setFillColor(CARTE)
    c.roundRect(MARGE, H - 21.5 * mm, 21 * mm, 12 * mm, 2 * mm, stroke=0, fill=1)
    c.setFont("Ecran", 20)
    c.setFillColor(CORAIL)
    c.drawCentredString(MARGE + 10.5 * mm, H - 17.3 * mm, f"CH {chaine}")
    c.setFont("Titre", 19)
    c.setFillColor(CREME)
    c.drawString(MARGE + 27 * mm, H - 15.3 * mm, titre)
    c.setFont("Texte", 8)
    c.setFillColor(GRIS_CLAIR)
    c.drawString(MARGE + 27 * mm, H - 21 * mm, perimetre)


def pied(c, numero):
    c.setStrokeColor(FILET)
    c.setLineWidth(0.6)
    c.line(MARGE, 14 * mm, L - MARGE, 14 * mm)
    c.setFont("Texte", 7)
    c.setFillColor(GRIS)
    c.drawString(MARGE, 9.5 * mm, "Observatoire IPTV 2024 · Rapport de résultats · Source : Arcom / Ifop, juin 2024 "
                                  "(data.gouv.fr, Licence Ouverte 2.0)")
    c.setFont("Ecran", 13)
    c.setFillColor(CORAIL_FONCE)
    c.drawRightString(L - MARGE, 9.3 * mm, f"{numero:02d}")


def titre_section(c, texte, y, x=MARGE):
    c.setFont("Titre", 12.5)
    c.setFillColor(ENCRE)
    c.drawString(x, y, texte)
    c.setFillColor(CORAIL)
    c.rect(x, y - 2.6 * mm, 8 * mm, 0.8 * mm, stroke=0, fill=1)
    return y - 9 * mm


def note(c, texte, y, x=MARGE, largeur=LARGEUR):
    """Petite note grise (précision de méthode sous un graphique)."""
    return ecrire(c, texte, x, y, largeur, taille=7.5, couleur=GRIS, interligne=1.35) - 1.5 * mm


def lecture(c, texte, y, x=MARGE, largeur=LARGEUR):
    """Encadré « Lecture : » sous un graphique (bande corail à gauche, comme dans l'app)."""
    segments = [("Lecture :", "Gras"), (" " + texte, "Texte")]
    h = hauteur_texte(segments, largeur - 10 * mm) + 5 * mm
    c.setFillColor(LECTURE_FOND)
    c.roundRect(x, y - h, largeur, h, 2 * mm, stroke=0, fill=1)
    c.setFillColor(CORAIL)
    c.rect(x, y - h, 1.2 * mm, h, stroke=0, fill=1)
    ecrire(c, segments, x + 5.5 * mm, y - 5.4 * mm, largeur - 10 * mm)
    return y - h - 6 * mm


def encadre(c, texte, y, x=MARGE, largeur=LARGEUR, fond=INFO_FOND, bande=TURQUOISE_FONCE):
    """Encadré d'information (bande turquoise)."""
    h = hauteur_texte(texte, largeur - 10 * mm, 9) + 5 * mm
    c.setFillColor(fond)
    c.roundRect(x, y - h, largeur, h, 2 * mm, stroke=0, fill=1)
    c.setFillColor(bande)
    c.rect(x, y - h, 1.2 * mm, h, stroke=0, fill=1)
    ecrire(c, texte, x + 5.5 * mm, y - 5.2 * mm, largeur - 10 * mm, taille=9)
    return y - h - 6 * mm


def cartes_chiffres(c, cartes, y, hauteur=24 * mm):
    """Rangée de cartes blanches « grand chiffre + légende ». cartes = [(valeur, légende, couleur), …]."""
    ecart = 5 * mm
    larg = (LARGEUR - ecart * (len(cartes) - 1)) / len(cartes)
    for i, (valeur, legende, couleur) in enumerate(cartes):
        x = MARGE + i * (larg + ecart)
        c.setFillColor(white)
        c.setStrokeColor(FILET)
        c.setLineWidth(0.8)
        c.roundRect(x, y - hauteur, larg, hauteur, 3 * mm, stroke=1, fill=1)
        c.setFont("Titre", 21 if len(cartes) <= 3 else 18)
        c.setFillColor(couleur)
        c.drawString(x + 4.5 * mm, y - 11.5 * mm, valeur)
        ecrire(c, legende, x + 4.5 * mm, y - 17.5 * mm, larg - 9 * mm, taille=8, couleur=GRIS, interligne=1.3,
               max_lignes=2)
    return y - hauteur - 8 * mm


def cartes_sombres(c, cartes, y, hauteur=28 * mm):
    """Cartes sombres avec une jauge (modes d'accès). cartes = [(pourcentage, légende, couleur), …]."""
    ecart = 5 * mm
    larg = (LARGEUR - ecart * (len(cartes) - 1)) / len(cartes)
    for i, (p, legende, couleur) in enumerate(cartes):
        x = MARGE + i * (larg + ecart)
        c.setFillColor(NUIT)
        c.roundRect(x, y - hauteur, larg, hauteur, 3 * mm, stroke=0, fill=1)
        c.setFont("Titre", 24)
        c.setFillColor(couleur)
        c.drawString(x + 5 * mm, y - 13 * mm, f"{fr(p)} %")
        c.setFont("Texte", 8.5)
        c.setFillColor(CREME)
        c.drawString(x + 5 * mm, y - 19 * mm, legende)
        c.setFillColor(CADRE)
        c.roundRect(x + 5 * mm, y - 23.5 * mm, larg - 10 * mm, 1.6 * mm, 0.8 * mm, stroke=0, fill=1)
        c.setFillColor(couleur)
        c.roundRect(x + 5 * mm, y - 23.5 * mm, (larg - 10 * mm) * p / 100, 1.6 * mm, 0.8 * mm, stroke=0, fill=1)
    return y - hauteur - 6 * mm


def barres_guide(c, t, y, x=MARGE, largeur=LARGEUR, maximum=100, nb_accent=2, part_libelle=0.46):
    """
    Barres « guide des programmes » : numéro + libellé à gauche (sur 2 lignes si besoin), barre à droite.
    t : tableau avec les colonnes libelle et pct.
    """
    larg_lib = largeur * part_libelle
    x_barre = x + larg_lib + 2 * mm
    larg_barre = x + largeur - x_barre
    for i, r in t.reset_index(drop=True).iterrows():
        texte = str(r["libelle"])
        nb = min(len(_lignes(texte, larg_lib - 14 * mm, 8.5)), 2)
        h = 7.5 * mm if nb == 1 else 10.5 * mm
        c.setFillColor(PISTE)
        c.roundRect(x, y - h, larg_lib, h, 1.8 * mm, stroke=0, fill=1)
        c.roundRect(x_barre, y - h, larg_barre, h, 1.8 * mm, stroke=0, fill=1)
        c.setFont("Ecran", 12.5)
        c.setFillColor(GRIS)
        c.drawString(x + 3 * mm, y - h / 2 - 1.3 * mm, f"{i + 1:02d}")
        haut_texte = y - h / 2 + (1.6 * mm if nb == 2 else -1.1 * mm)
        ecrire(c, [(texte, "Gras")], x + 10.5 * mm, haut_texte, larg_lib - 14 * mm, taille=8.5,
               interligne=1.25, max_lignes=2)
        w = max(r["pct"] / maximum * larg_barre, 2 * mm)
        c.setFillColor(CORAIL if i < nb_accent else TURQUOISE)
        c.roundRect(x_barre, y - h, w, h, 1.8 * mm, stroke=0, fill=1)
        valeur = f"{fr(r['pct'])} %"
        c.setFont("Gras", 8.5)
        c.setFillColor(NUIT)
        if pdfmetrics.stringWidth(valeur, "Gras", 8.5) + 4 * mm <= w:      # le chiffre tient dans la barre
            c.drawRightString(x_barre + w - 2.2 * mm, y - h / 2 - 1.1 * mm, valeur)
        else:                                                               # sinon, juste après la barre
            c.drawString(x_barre + w + 1.8 * mm, y - h / 2 - 1.1 * mm, valeur)
        y -= h + 2 * mm
    return y - 2 * mm


def barre_100(c, titre, t, y, x=MARGE, largeur=LARGEUR):
    """Barre empilée à 100 % (une part colorée par modalité) + légende avec toutes les modalités."""
    c.setFont("Gras", 8.5)
    c.setFillColor(ENCRE)
    c.drawString(x, y, titre)
    y -= 8.5 * mm
    xx = x
    c.saveState()
    chemin = c.beginPath()
    chemin.roundRect(x, y, largeur, 6.5 * mm, 1.8 * mm)
    c.clipPath(chemin, stroke=0, fill=0)
    for (_, r), coul in zip(t.iterrows(), COULEURS_PARTS):
        w = largeur * r["pct"] / 100
        c.setFillColor(coul)
        c.rect(xx, y, w, 6.5 * mm, stroke=0, fill=1)
        if r["pct"] >= 7:
            c.setFont("Gras", 8)
            c.setFillColor(NUIT)
            c.drawString(xx + 2 * mm, y + 2.2 * mm, f"{fr(r['pct'])} %")
        xx += w
    c.restoreState()
    y -= 5 * mm
    xx = x
    for (_, r), coul in zip(t.iterrows(), COULEURS_PARTS):
        etiquette = f"{r['libelle']} · {fr(r['pct'])} %"
        w = pdfmetrics.stringWidth(etiquette, "Texte", 7.5) + 9 * mm
        if xx + w > x + largeur:
            xx, y = x, y - 4.5 * mm
        c.setFillColor(coul)
        c.roundRect(xx, y - 0.3 * mm, 2.6 * mm, 2.6 * mm, 0.6 * mm, stroke=0, fill=1)
        c.setFont("Texte", 7.5)
        c.setFillColor(GRIS)
        c.drawString(xx + 4 * mm, y, etiquette)
        xx += w
    return y - 8 * mm


def colonnes(c, t, y, x=MARGE, largeur=LARGEUR, hauteur=42 * mm, maximum=None, couleur=TURQUOISE,
             format_valeur=lambda v: f"{fr(v)} %", taille_libelle=7.5):
    """Histogramme en colonnes verticales arrondies, valeur au-dessus, libellé dessous (2 lignes max)."""
    maximum = maximum or max(t["valeur"].max(), 1) * 1.12
    n = len(t)
    pas = largeur / n
    larg_col = pas * 0.62
    base = y - hauteur
    c.setStrokeColor(FILET)
    c.setLineWidth(0.6)
    c.line(x, base, x + largeur, base)
    for i, (_, r) in enumerate(t.iterrows()):
        cx = x + i * pas + (pas - larg_col) / 2
        h = (hauteur - 6 * mm) * r["valeur"] / maximum
        c.setFillColor(r.get("couleur", couleur) if "couleur" in t else couleur)
        c.roundRect(cx, base, larg_col, max(h, 0.5 * mm), min(1.6 * mm, larg_col / 3), stroke=0, fill=1)
        c.setFont("Gras", 8)
        c.setFillColor(ENCRE)
        c.drawCentredString(cx + larg_col / 2, base + h + 1.6 * mm, format_valeur(r["valeur"]))
        lignes = _lignes(str(r["libelle"]), pas - 1.5 * mm, taille_libelle)[:2]
        yy = base - 4 * mm
        c.setFont("Texte", taille_libelle)
        c.setFillColor(GRIS)
        for ligne in lignes:
            c.drawCentredString(cx + larg_col / 2, yy, " ".join(m for m, _ in ligne))
            yy -= taille_libelle * 1.25
    return base - 12 * mm


def crans(c, lignes, y, x=MARGE, largeur=LARGEUR):
    """Notes sur 10 en « barre de volume » : 10 crans de hauteur croissante, allumés jusqu'à la note."""
    for nom, note_sur_10 in lignes:
        c.setFont("Gras", 9)
        c.setFillColor(ENCRE)
        c.drawString(x, y - 7 * mm, nom)
        x0, larg = x + 28 * mm, largeur - 28 * mm - 18 * mm
        pas = larg / 10
        for i in range(10):
            h = (3 + i * 0.75) * mm
            c.setFillColor(TURQUOISE if i < round(note_sur_10) else PISTE)
            c.roundRect(x0 + i * pas, y - 9 * mm, pas - 1.2 * mm, h, 0.8 * mm, stroke=0, fill=1)
        c.setFont("Ecran", 22)
        c.setFillColor(ENCRE)
        c.drawRightString(x + largeur, y - 8.5 * mm, fr(note_sur_10, 1))
        y -= 13 * mm
    return y - 2 * mm


def tableau(c, entetes, lignes, y, largeurs, x=MARGE, alignements=None, taille=8.5, hauteur_ligne=7 * mm,
            couleurs=None):
    """Tableau sobre : en-tête sombre, lignes alternées. couleurs[i][j] = couleur de texte d'une cellule."""
    alignements = alignements or ["g"] + ["d"] * (len(entetes) - 1)
    total = sum(largeurs)
    c.setFillColor(NUIT)
    c.roundRect(x, y - hauteur_ligne, total, hauteur_ligne, 1.5 * mm, stroke=0, fill=1)

    def cellule(texte, xx, w, align, yy, police, couleur):
        c.setFont(police, taille)
        c.setFillColor(couleur)
        if align == "g":
            c.drawString(xx + 2.5 * mm, yy, texte)
        else:
            c.drawRightString(xx + w - 2.5 * mm, yy, texte)

    xx = x
    for e, w, a in zip(entetes, largeurs, alignements):
        cellule(e, xx, w, a, y - hauteur_ligne + 2.4 * mm, "Gras", CREME)
        xx += w
    y -= hauteur_ligne
    for i, ligne in enumerate(lignes):
        if i % 2:
            c.setFillColor(PISTE)
            c.rect(x, y - hauteur_ligne, total, hauteur_ligne, stroke=0, fill=1)
        xx = x
        for j, (v, w, a) in enumerate(zip(ligne, largeurs, alignements)):
            couleur = (couleurs[i][j] if couleurs else None) or ENCRE
            cellule(str(v), xx, w, a, y - hauteur_ligne + 2.4 * mm, "Gras" if j == 0 else "Texte", couleur)
            xx += w
        y -= hauteur_ligne
    c.setStrokeColor(FILET)
    c.setLineWidth(0.6)
    c.line(x, y, x + total, y)
    return y - 6 * mm


def puces(c, items, y, x=MARGE, largeur=LARGEUR, taille=9.5):
    """Liste à puces : items = [(début en gras, suite), …]."""
    for gras, suite in items:
        c.setFillColor(CORAIL)
        c.roundRect(x, y - 0.6 * mm, 2.4 * mm, 2.4 * mm, 0.6 * mm, stroke=0, fill=1)
        y = ecrire(c, [(gras, "Gras"), (" " + suite, "Texte")], x + 6 * mm, y, largeur - 6 * mm, taille=taille)
        y -= 2.8 * mm
    return y


def icone_tele(c, x, y, l, couleur_cadre=CADRE, couleur_ecran=NUIT_2):
    """Petit pictogramme de télé (logo de l'observatoire)."""
    h = l * 0.62
    c.setFillColor(couleur_cadre)
    c.roundRect(x, y, l, h, l * 0.12, stroke=0, fill=1)
    c.setFillColor(couleur_ecran)
    c.roundRect(x + l * 0.08, y + l * 0.08, l * 0.84, h - l * 0.16, l * 0.06, stroke=0, fill=1)
    p = c.beginPath()
    cx, cy = x + l / 2, y + h / 2
    p.moveTo(cx - l * 0.09, cy - l * 0.12)
    p.lineTo(cx - l * 0.09, cy + l * 0.12)
    p.lineTo(cx + l * 0.14, cy)
    p.close()
    c.setFillColor(CORAIL)
    c.drawPath(p, stroke=0, fill=1)
    c.setFillColor(couleur_cadre)
    c.roundRect(x + l * 0.32, y - l * 0.09, l * 0.36, l * 0.06, l * 0.03, stroke=0, fill=1)


# =============================================================================
# 4. Les pages
# =============================================================================
# Plan du rapport : (clé du signet, numéro de chaîne, titre, description, page)
PLAN = [
    ("synthese", "01", "Synthèse", "Les chiffres clés, les modes d'accès et les contenus regardés", 3),
    ("profil", "02", "Profil des utilisateurs", "Sexe, âge, catégorie socioprofessionnelle, lieu de vie", 4),
    ("usages", "03", "Usages", "Accès gratuit ou payant, ancienneté, découverte de l'IPTV", 5),
    ("motivations", "04", "Motivations", "Les raisons d'utiliser l'IPTV, du plus au moins cité", 6),
    ("comparaisons", "05", "Profils et réponses libres", "Écarts selon le sexe et l'âge, autres services cités", 7),
    ("satisfaction", "06", "Satisfaction et risques", "Notes sur 10 et risques perçus", 8),
    ("conclusion", "07", "Conclusion", "Les enseignements de l'étude", 9),
    ("methode", "08", "Méthode et limites", "Données, redressement, précautions de lecture", 10),
]


def debut_page(c, cle, chaine, titre, perimetre):
    """Bandeau + signet (sommaire cliquable et panneau « signets » des lecteurs PDF)."""
    c.bookmarkPage(cle)
    c.addOutlineEntry(f"{chaine}  {titre}", cle, level=0)
    entete(c, chaine, titre, perimetre)


def couverture(c, s, contexte):
    fond_page(c, NUIT)

    # Motif discret : un grand écran au trait, qui déborde à droite, avec des lignes de balayage
    c.saveState()
    c.setStrokeColor(HexColor("#1d2a34"))
    c.setLineWidth(1.2)
    ex, ey, el, eh = 104 * mm, H - 108 * mm, 140 * mm, 70 * mm
    c.roundRect(ex, ey, el, eh, 8 * mm, stroke=1, fill=0)
    c.roundRect(ex + 7 * mm, ey + 7 * mm, el - 14 * mm, eh - 14 * mm, 4 * mm, stroke=1, fill=0)
    c.setStrokeColor(HexColor("#17242e"))
    c.setLineWidth(0.5)
    for i in range(1, 16):
        yy = ey + 7 * mm + i * (eh - 14 * mm) / 16
        c.line(ex + 9 * mm, yy, ex + el - 9 * mm, yy)
    c.restoreState()

    # En-tête : logo + mentions
    icone_tele(c, MARGE, H - 27 * mm, 11 * mm)
    c.setFont("Gras", 9)
    c.setFillColor(CREME)
    c.drawString(MARGE + 15 * mm, H - 21.3 * mm, "OBSERVATOIRE IPTV 2024")
    c.setFont("Texte", 7.5)
    c.setFillColor(GRIS_CLAIR)
    c.drawString(MARGE + 15 * mm, H - 25.4 * mm, "Tableau de bord des usages de l'IPTV illicite")
    c.setFont("Gras", 7.5)
    c.drawRightString(L - MARGE, H - 21.3 * mm, "RAPPORT DE RÉSULTATS")
    c.setFont("Texte", 7.5)
    c.drawRightString(L - MARGE, H - 25.4 * mm, f"Édition du {contexte['date']}")

    # Titre
    y = H - 124 * mm
    c.setFont("Gras", 9)
    c.setFillColor(TURQUOISE)
    c.drawString(MARGE, y, "ÉTUDE ARCOM / IFOP · JUIN 2024")
    y -= 15 * mm
    for ligne in ("La consommation illicite", "de contenus audiovisuels", "en IPTV"):
        c.setFont("Titre", 31)
        c.setFillColor(CREME)
        c.drawString(MARGE, y, ligne)
        y -= 12.5 * mm
    c.setFillColor(CORAIL)
    c.rect(MARGE, y + 3 * mm, 22 * mm, 1.4 * mm, stroke=0, fill=1)
    y = ecrire(c, "Profil, pratiques, motivations et satisfaction des utilisateurs d'IPTV : les résultats de "
                  "l'enquête menée auprès de 600 utilisateurs.", MARGE, y - 7 * mm, 120 * mm, taille=11.5,
               couleur=HexColor("#c9d3d9"), interligne=1.45)

    # Trois chiffres clés, séparés par des filets
    y = 80 * mm
    gratuit = 100 - s.pct_oui("acces_payant")
    chiffres = [(f"{fr(gratuit)} %", "des utilisateurs accèdent\nà l'IPTV sans payer", CORAIL),
                (f"{fr(s.moyenne('age'))} ans", "d'âge moyen", CREME),
                (f"{fr(s.moyenne('sat_iptv'), 1)}/10", "de satisfaction\nenvers l'IPTV", TURQUOISE)]
    larg = LARGEUR / 3
    for i, (val, leg, coul) in enumerate(chiffres):
        x = MARGE + i * larg + (6 * mm if i else 0)
        if i:
            c.setStrokeColor(CADRE)
            c.setLineWidth(0.8)
            c.line(MARGE + i * larg, y - 18 * mm, MARGE + i * larg, y + 10 * mm)
        c.setFont("Titre", 30)
        c.setFillColor(coul)
        c.drawString(x, y, val)
        c.setFont("Texte", 8.5)
        c.setFillColor(GRIS_CLAIR)
        for k, morceau in enumerate(leg.split("\n")):
            c.drawString(x, y - 7 * mm - k * 4 * mm, morceau)

    # Bloc « périmètre » : les réglages de l'application au moment de l'export
    cy, ch = 26 * mm, 30 * mm
    c.setFillColor(CARTE)
    c.roundRect(MARGE, cy, LARGEUR, ch, 3 * mm, stroke=0, fill=1)
    c.setFillColor(CORAIL)
    c.rect(MARGE, cy, 1.2 * mm, ch, stroke=0, fill=1)
    infos = [("PÉRIMÈTRE", contexte["perimetre"]),
             ("RÉSULTATS", "Redressés (profil Arcom)" if s.redresse else "Bruts (non pondérés)"),
             ("RÉPONDANTS", f"{len(s.d)} sur {contexte['n_total']}"),
             ("MARGE D'ERREUR", f"± {fr(s.marge_erreur(), 1)} points")]
    parts = [0.30, 0.32, 0.18, 0.20]
    x = MARGE + 7 * mm
    for (etiq, val), part in zip(infos, parts):
        w = (LARGEUR - 12 * mm) * part
        c.setFont("Gras", 7)
        c.setFillColor(GRIS_CLAIR)
        c.drawString(x, cy + ch - 9 * mm, etiq)
        ecrire(c, [(val, "Gras")], x, cy + ch - 16 * mm, w - 4 * mm, taille=10, couleur=CREME, interligne=1.3,
               max_lignes=2)
        x += w
    c.setFont("Texte", 7)
    c.setFillColor(GRIS_CLAIR)
    source = ("Source : Arcom / Ifop, « Consommation illicite de contenus audiovisuels en IPTV », 2024 · "
              "data.gouv.fr, Licence Ouverte 2.0 · Crédit : Arcom")
    c.drawString(MARGE, 15 * mm, source)
    c.linkURL(URL_DONNEES, (MARGE, 14 * mm, MARGE + pdfmetrics.stringWidth(source, "Texte", 7), 18 * mm),
              relative=0, thickness=0)
    c.showPage()


def sommaire(c, s, contexte):
    fond_page(c)
    c.setFillColor(NUIT)
    c.rect(0, H - 8 * mm, L, 8 * mm, stroke=0, fill=1)
    c.setFillColor(CORAIL)
    c.rect(0, H - 9 * mm, L, 1 * mm, stroke=0, fill=1)
    y = H - 36 * mm
    c.setFont("Gras", 8.5)
    c.setFillColor(TURQUOISE_FONCE)
    c.drawString(MARGE, y + 10 * mm, "GUIDE DES PROGRAMMES")
    c.setFont("Titre", 30)
    c.setFillColor(ENCRE)
    c.drawString(MARGE, y, "Sommaire")
    y -= 16 * mm
    for cle, chaine, titre, description, page in PLAN:
        h = 17 * mm
        c.setFillColor(white)
        c.setStrokeColor(FILET)
        c.setLineWidth(0.7)
        c.roundRect(MARGE, y - h, LARGEUR, h, 2.5 * mm, stroke=1, fill=1)
        c.setFillColor(NUIT)
        c.roundRect(MARGE + 3 * mm, y - h + 3 * mm, 20 * mm, h - 6 * mm, 2 * mm, stroke=0, fill=1)
        c.setFont("Ecran", 19)
        c.setFillColor(CORAIL)
        c.drawCentredString(MARGE + 13 * mm, y - h / 2 - 2.2 * mm, f"CH {chaine}")
        c.setFont("Titre", 12.5)
        c.setFillColor(ENCRE)
        c.drawString(MARGE + 29 * mm, y - 7.2 * mm, titre)
        c.setFont("Texte", 8.5)
        c.setFillColor(GRIS)
        c.drawString(MARGE + 29 * mm, y - 12.4 * mm, description)
        c.setFont("Ecran", 18)
        c.setFillColor(CORAIL_FONCE)
        c.drawRightString(L - MARGE - 5 * mm, y - h / 2 - 2 * mm, f"p. {page:02d}")
        c.linkRect("", cle, (MARGE, y - h, L - MARGE, y), relative=0, thickness=0)
        y -= h + 3 * mm

    # À propos de ce rapport
    y -= 4 * mm
    y = titre_section(c, "À propos de ce rapport", y)
    filtres = ("Les chapitres 01 à 06 portent sur les répondants sélectionnés dans le tableau de bord ; "
               "la conclusion et la méthode portent toujours sur l'ensemble des 600 répondants.")
    redressement = ("Les résultats sont redressés : chaque répondant est pondéré pour que l'échantillon ait le profil "
                    "(sexe, âge, CSP) des utilisateurs d'IPTV mesuré par l'Arcom." if s.redresse else
                    "Les résultats sont bruts : chaque répondant compte pour 1, sans redressement.")
    y = ecrire(c, [("Périmètre : ", "Gras"), (f"{contexte['perimetre']} ({len(s.d)} répondants). {filtres}", "Texte")],
               MARGE, y, LARGEUR)
    y = ecrire(c, [("Calcul : ", "Gras"), (redressement, "Texte")], MARGE, y - 1.5 * mm, LARGEUR)
    y = ecrire(c, [("Précision : ", "Gras"),
                   (f"un pourcentage de 50 % est précis à ± {fr(s.marge_erreur(), 1)} points près (à 95 %). "
                    f"Les écarts plus petits que cette marge ne sont pas interprétables.", "Texte")],
               MARGE, y - 1.5 * mm, LARGEUR)
    if len(s.d) < 50:
        encadre(c, f"Attention : seulement {len(s.d)} répondants correspondent aux filtres choisis. Les pourcentages "
                   f"de ce rapport sont fragiles et doivent être lus comme des ordres de grandeur.", y - 3 * mm,
                fond=LECTURE_FOND, bande=CORAIL)
    pied(c, 2)
    c.showPage()


def page_synthese(c, s, contexte, numero):
    debut_page(c, "synthese", "01", "Synthèse", contexte["bandeau"])
    y = HAUT_CONTENU
    gratuit = 100 - s.pct_oui("acces_payant")
    y = cartes_chiffres(c, [(f"{fr(s.moyenne('age'))} ans", "d'âge moyen", ENCRE),
                            (f"{fr(gratuit)} %", "accèdent à l'IPTV sans payer", CORAIL_FONCE),
                            (f"{fr(s.moyenne('sat_iptv'), 1)} / 10", "de satisfaction moyenne envers l'IPTV",
                             TURQUOISE_FONCE)], y)
    y = titre_section(c, "Modes d'accès à l'IPTV", y)
    y = cartes_sombres(c, [(s.pct_oui("usage_appli"), "une application", CORAIL),
                           (s.pct_oui("usage_boitier"), "un boîtier ou une clé HDMI", TURQUOISE),
                           (s.pct_oui("usage_liens"), "des liens vers des flux", HexColor("#8fa6c9"))], y)
    plusieurs = s.part(s.d["nb_types_acces"] >= 2)
    y = lecture(c, f"{round(s.pct_oui('usage_appli') / 10)} utilisateurs sur 10 passent par une application. Les "
                   f"modes d'accès se cumulent : {fr(plusieurs)} % en combinent au moins deux, d'où un total "
                   f"supérieur à 100 %.", y)
    y = titre_section(c, "Contenus regardés via l'IPTV", y - 1 * mm)
    t = s.classement(s.items("Contenus regardés")).head(6)
    y = barres_guide(c, t, y, part_libelle=0.40)
    lecture(c, f"{fr(t['pct'].iloc[0])} % des utilisateurs regardent des {t['libelle'].iloc[0].lower()} via l'IPTV, "
               f"au moins de temps en temps : c'est le contenu le plus regardé, devant les "
               f"{t['libelle'].iloc[1].lower()} ({fr(t['pct'].iloc[1])} %).", y)
    pied(c, numero)
    c.showPage()


def page_profil(c, s, contexte, numero):
    debut_page(c, "profil", "02", "Profil des utilisateurs", contexte["bandeau"])
    y = HAUT_CONTENU
    moins_35 = s.part(s.d["age"] < 35)
    y = cartes_chiffres(c, [(f"{fr(s.moyenne('age'))} ans", "âge moyen", ENCRE),
                            (f"{fr(moins_35)} %", "ont moins de 35 ans", CORAIL_FONCE),
                            (f"{fr(s.pct_oui('usage_svod'))} %", "utilisent aussi une plateforme SVOD légale",
                             TURQUOISE_FONCE)], y)
    y = titre_section(c, "Qui sont les utilisateurs ?", y)
    for titre, col in [("Sexe", "sexe"), ("Tranche d'âge", "tranche_age"), ("Catégorie socioprofessionnelle", "csp"),
                       ("Taille de la commune", "taille_commune")]:
        y = barre_100(c, titre, s.repartition(col, contexte["ordres"].get(col)), y)
    sexe = s.repartition("sexe").set_index("libelle")["pct"]
    y = lecture(c, f"{fr(sexe.get('Homme', 0))} % des utilisateurs sont des hommes et {fr(sexe.get('Femme', 0))} % "
                   f"des femmes ; {fr(moins_35)} % ont moins de 35 ans.", y + 2 * mm)

    y = titre_section(c, "Pyramide des âges (classes de 5 ans)", y - 1 * mm)
    bornes = list(range(15, 80, 5))
    classes = pd.cut(s.d["age"], bins=bornes + [200], right=False,
                     labels=[f"{b}-{b + 4}" for b in bornes[:-1]] + [f"{bornes[-1]}+"])
    w = s.w()
    t = (w.groupby(classes, observed=False).sum() / w.sum() * 100).reset_index()
    t.columns = ["libelle", "valeur"]
    y = colonnes(c, t, y, hauteur=40 * mm, couleur=TURQUOISE, taille_libelle=7)
    ordre = s.d["age"].argsort().to_numpy()
    cumul = w.to_numpy()[ordre].cumsum()
    mediane = s.d["age"].to_numpy()[ordre][np.searchsorted(cumul, cumul[-1] / 2)] if len(s.d) else np.nan
    lecture(c, f"la moitié des utilisateurs a moins de {mediane:.0f} ans. Chaque colonne donne la part des "
               f"utilisateurs dans la classe d'âge.", y)
    pied(c, numero)
    c.showPage()


def page_usages(c, s, contexte, numero):
    debut_page(c, "usages", "03", "Usages de l'IPTV", contexte["bandeau"])
    y = HAUT_CONTENU
    gratuit = 100 - s.pct_oui("acces_payant")
    y = cartes_chiffres(c, [(f"{fr(gratuit)} %", "y accèdent gratuitement", CORAIL_FONCE),
                            (f"{fr(100 - gratuit)} %", "paient (achat unique ou abonnement)", TURQUOISE_FONCE),
                            (f"{fr(s.pct_oui('usage_svod'))} %", "utilisent aussi une plateforme SVOD", ENCRE),
                            (f"{fr(s.pct_oui('usage_tv_payante'))} %", "ont aussi une TV payante", ENCRE)], y)
    demi = (LARGEUR - 8 * mm) / 2
    x2 = MARGE + demi + 8 * mm
    titre_section(c, "Gratuit ou payant", y)
    titre_section(c, "Ancienneté d'usage", y, x=x2)
    y -= 9 * mm
    acces = s.repartition("acces", contexte["ordres"].get("acces"))
    y_g = barres_guide(c, acces, y, x=MARGE, largeur=demi, maximum=max(acces["pct"].max() * 1.3, 1), part_libelle=0.58)
    anc = s.repartition("anciennete", contexte["ordres"].get("anciennete")).rename(columns={"pct": "valeur"})
    y_d = colonnes(c, anc, y, x=x2, largeur=demi, hauteur=44 * mm, couleur=TURQUOISE, taille_libelle=7)
    y = min(y_g, y_d)
    plus_un_an = anc.set_index("libelle")["valeur"].reindex(["1 à 3 ans", "3 à 5 ans", "> 5 ans"]).sum()
    y = lecture(c, f"{round(gratuit / 10)} utilisateurs sur 10 ne paient pas ; le cas le plus fréquent est "
                   f"« {acces.loc[acces['pct'].idxmax(), 'libelle']} » ({fr(acces['pct'].max())} %). "
                   f"{fr(plus_un_an)} % utilisent l'IPTV depuis plus d'un an : la pratique est installée.", y)
    y = titre_section(c, "Comment ont-ils découvert l'IPTV ?", y - 1 * mm)
    decouverte = s.classement(s.items("Découverte de l'IPTV")).head(6)
    y = barres_guide(c, decouverte, y, nb_accent=1, part_libelle=0.52)
    y = lecture(c, f"« {decouverte['libelle'].iloc[0]} » : {fr(decouverte['pct'].iloc[0])} % des utilisateurs ont "
                   f"découvert l'IPTV ainsi, loin devant les publicités. Plusieurs réponses possibles.", y)
    note(c, "Les six modes de découverte les plus cités sont affichés ; « Autres » et « Je ne m'en souviens plus » "
            "sont exclus.", y + 3 * mm)
    pied(c, numero)
    c.showPage()


def page_motivations(c, s, contexte, numero):
    debut_page(c, "motivations", "04", "Motivations d'usage", contexte["bandeau"])
    y = HAUT_CONTENU
    t = s.classement(s.items("Motivations"))
    y = ecrire(c, f"Aucune motivation ne domine : les cinq premières sont citées par {fr(t['pct'].iloc[4])} à "
                  f"{fr(t['pct'].iloc[0])} % des utilisateurs. Plusieurs réponses étaient possibles.",
               MARGE, y, LARGEUR, taille=10) - 3 * mm
    y = barres_guide(c, t, y, maximum=max(t["pct"].max() * 1.1, 1), nb_accent=3, part_libelle=0.56)
    y = lecture(c, f"« {t['libelle'].iloc[0]} » est la raison la plus citée ({fr(t['pct'].iloc[0])} %), "
                   f"juste devant « {t['libelle'].iloc[1]} » ({fr(t['pct'].iloc[1])} %).", y)
    note(c, "« Autres » et « Aucune de ces raisons » ne sont pas affichés. Les barres sont à l'échelle de la "
            "motivation la plus citée.", y + 3 * mm)
    pied(c, numero)
    c.showPage()


def page_comparaisons(c, s, contexte, numero):
    debut_page(c, "comparaisons", "05", "Profils et réponses libres", contexte["bandeau"])
    y = HAUT_CONTENU
    y = titre_section(c, "Les motivations principales selon le profil", y)
    t = s.classement(s.items("Motivations")).head(5)
    groupes = [("sexe", g) for g in ["Homme", "Femme"]] + \
              [("tranche_age", g) for g in ["15-24 ans", "25-34 ans", "35-49 ans", "50-64 ans", "65 ans et +"]]
    groupes = [(col, g) for col, g in groupes if (s.d[col] == g).sum() > 0]
    # Une variable filtrée sur un seul groupe n'apporte rien à la comparaison : on la retire
    groupes = [(col, g) for col, g in groupes if s.d[col].nunique() >= 2]
    if not groupes:
        y = encadre(c, "Les filtres ne laissent qu'un seul groupe de sexe et d'âge : pas de comparaison possible "
                       "dans cette sélection.", y)
    entetes = ["Motivation", "Ensemble"] + [g.replace(" ans", "").replace(" et +", "+") for _, g in groupes]
    lignes, couleurs, signif = [], [], []
    for _, r in t.iterrows():
        valeurs = [s.pct_oui(r["colonne"], s.d[s.d[col] == g]) for col, g in groupes]
        libelle = r["libelle"]
        while pdfmetrics.stringWidth(libelle, "Gras", 8) > 64 * mm:
            libelle = libelle[:-2].rstrip() + "…"
        lignes.append([libelle, f"{fr(r['pct'])} %"] + [f"{fr(v)} %" for v in valeurs])
        ecarts = [CORAIL_FONCE if v - r["pct"] >= 5 else (TURQUOISE_FONCE if r["pct"] - v >= 5 else None)
                  for v in valeurs]
        couleurs.append([None, None] + ecarts)
        p_sexe = p_khi2_prudent(s.d, r["colonne"], "sexe")
        p_age = p_khi2_prudent(s.d, r["colonne"], "tranche_age")
        signif.append((libelle, p_sexe, p_age))
    reste = LARGEUR - 66 * mm
    largeurs = [66 * mm] + [reste / (len(entetes) - 1)] * (len(entetes) - 1)
    if groupes:
        y = tableau(c, entetes, lignes, y, largeurs, taille=7.8, couleurs=couleurs)
    lien = [f"« {lib} » ({'sexe' if ps < 0.05 else ''}{' et ' if ps < 0.05 and pa < 0.05 else ''}"
            f"{'âge' if pa < 0.05 else ''})" for lib, ps, pa in signif if ps < 0.05 or pa < 0.05]
    texte = ("en corail, les groupes qui citent la motivation au moins 5 points de plus que l'ensemble ; en "
             "turquoise, au moins 5 points de moins. ")
    texte += (f"Le test du khi² (corrigé de la pondération) confirme un lien pour : {', '.join(lien)}. Les autres "
              f"écarts peuvent venir du hasard." if lien else
              "Le test du khi² (corrigé de la pondération) ne confirme aucun lien : ces écarts peuvent venir du hasard.")
    if groupes:
        y = lecture(c, texte, y)
    petits = [g for col, g in groupes if (s.d[col] == g).sum() < 30]
    if petits:
        y = note(c, f"Moins de 30 répondants dans : {', '.join(petits)}. Pourcentages fragiles.", y + 3 * mm) - 3 * mm

    y = titre_section(c, "Avec leurs propres mots", y - 1 * mm)
    repondants = s.d[s.d["autre_service_texte"].notna()]
    if len(repondants) < 10:
        encadre(c, "Trop peu de réponses libres dans cette sélection pour les présenter.", y)
    else:
        y = ecrire(c, [("Question ouverte : ", "Gras"),
                       ("« En dehors des services mentionnés, quels autres services IPTV utilisez-vous ? » "
                        f"{len(repondants)} personnes ont répondu ; leurs réponses ont été regroupées par mots-clés.",
                        "Texte")], MARGE, y, LARGEUR) - 2 * mm
        services = s.classement(s.items("Autres services cités"), repondants).head(6)
        y = barres_guide(c, services, y, maximum=max(services["pct"].max() * 1.1, 1), part_libelle=0.40)
        y = lecture(c, f"parmi les répondants, {fr(services['pct'].iloc[0])} % citent "
                       f"{services['libelle'].iloc[0]}. Des plateformes légales reviennent souvent : pour une partie "
                       f"des utilisateurs, la frontière entre IPTV et offres légales semble floue.", y)
        verbatims = [f"« {v} »" for v in pd.concat([s.d["motivation_autre_texte"].dropna(),
                                                    s.d["decouverte_autre_texte"].dropna()]).astype(str)]
        if verbatims and y > 40 * mm:
            texte = "Réponses « autre, précisez » : " + " · ".join(verbatims)
            ecrire(c, [(texte, "Texte")], MARGE, y, LARGEUR, taille=8, couleur=GRIS,
                   max_lignes=int((y - 22 * mm) / (8 * 1.45)))
    pied(c, numero)
    c.showPage()


def page_satisfaction(c, s, contexte, numero):
    debut_page(c, "satisfaction", "06", "Satisfaction et risques perçus", contexte["bandeau"])
    y = HAUT_CONTENU
    demi = (LARGEUR - 8 * mm) / 2
    x2 = MARGE + demi + 8 * mm
    titre_section(c, "Satisfaction générale (note sur 10)", y)
    titre_section(c, "Satisfaction envers l'IPTV selon…", y, x=x2)
    y -= 9 * mm
    notes = [(nom, s.moyenne(col)) for nom, col in [("IPTV", "sat_iptv"), ("SVOD", "sat_svod"),
                                                     ("TV payante", "sat_tv_payante")]]
    y_g = crans(c, [(n, v) for n, v in notes if not np.isnan(v)], y, largeur=demi)
    g = []
    for nom, masque in [("Gratuit", s.d["acces_payant"] == False), ("Payant", s.d["acces_payant"] == True)]:  # noqa: E712
        g.append({"libelle": nom, "valeur": s.moyenne("sat_iptv", s.d[masque.fillna(False)]),
                  "couleur": CORAIL})
    for tranche in contexte["ordres"]["tranche_age"]:
        sous = s.d[s.d["tranche_age"] == tranche]
        if len(sous):
            g.append({"libelle": tranche, "valeur": s.moyenne("sat_iptv", sous), "couleur": TURQUOISE})
    g = pd.DataFrame(g).dropna()
    y_d = colonnes(c, g, y + 2 * mm, x=x2, largeur=demi, hauteur=38 * mm, maximum=10, taille_libelle=6.8,
                   format_valeur=lambda v: fr(v, 1))
    y = min(y_g, y_d)
    ecart = g["valeur"].max() - g["valeur"].min() if len(g) else 0
    y = lecture(c, f"les utilisateurs donnent en moyenne {fr(notes[0][1], 1)} / 10 à l'IPTV, contre "
                   f"{fr(notes[1][1], 1)} aux plateformes SVOD et {fr(notes[2][1], 1)} à la TV payante. "
                   f"Selon le mode d'accès ou l'âge, les notes varient de {fr(ecart, 1)} point au plus "
                   f"(en corail : gratuit / payant ; en turquoise : tranches d'âge).", y)
    y = note(c, "Chaque note est donnée par les utilisateurs du service concerné : les groupes diffèrent.",
             y + 3 * mm) - 3 * mm

    y = titre_section(c, "Risques perçus", y - 1 * mm)
    risques = s.classement(s.items("Risques perçus", garder_residuels=True))
    y = barres_guide(c, risques, y, part_libelle=0.56)
    aucun = risques.loc[risques["libelle"].str.startswith("Aucun"), "pct"]
    premier = risques[~risques["libelle"].str.startswith("Aucun")].iloc[0]
    nature = "juridique : " if premier["libelle"].startswith("Être sanctionné") else ""
    y = lecture(c, f"le risque le plus cité est {nature}« {premier['libelle']} » ({fr(premier['pct'])} %)"
                   + (f" ; {fr(aucun.iloc[0])} % ne voient aucun de ces risques." if len(aucun) else "."), y)
    note(c, "Plusieurs réponses possibles. Le risque électrique n'est demandé qu'aux utilisateurs de boîtier.",
         y + 3 * mm)
    pied(c, numero)
    c.showPage()


def page_conclusion(c, s_tous, contexte, numero):
    debut_page(c, "conclusion", "07", "Conclusion", "Ensemble des 600 répondants · " +
               ("résultats redressés" if s_tous.redresse else "résultats bruts"))
    s = s_tous
    y = HAUT_CONTENU
    motiv = s.classement(s.items("Motivations"))
    risques = s.classement(s.items("Risques perçus"))
    gratuit = 100 - s.pct_oui("acces_payant")
    y = cartes_chiffres(c, [(f"{fr(s.moyenne('age'))} ans", "âge moyen des utilisateurs", ENCRE),
                            (f"{fr(gratuit)} %", "accèdent à l'IPTV gratuitement", CORAIL_FONCE),
                            (f"{fr(s.moyenne('sat_iptv'), 1)} / 10", "satisfaction moyenne", TURQUOISE_FONCE)], y)
    y = titre_section(c, "Ce qu'il faut retenir", y)
    y = puces(c, [
        ("Un public jeune et souvent multi-équipé.", f"L'âge moyen est de {fr(s.moyenne('age'))} ans. Application, "
         "boîtier et liens sont souvent combinés."),
        ("Un usage majoritairement gratuit.", f"{fr(gratuit)} % des utilisateurs ne paient pas, souvent grâce aux "
         "identifiants d'un proche ; le bouche-à-oreille est le premier mode de découverte."),
        ("Des motivations dispersées.", f"La plus citée (« {motiv.iloc[0]['libelle']} », "
         f"{fr(motiv.iloc[0]['pct'])} %) devance à peine la gratuité, la limitation des abonnements et l'offre "
         "de films et de séries."),
        ("Une satisfaction moyenne.", f"{fr(s.moyenne('sat_iptv'), 1)} / 10 pour l'IPTV, au niveau de la TV payante "
         f"et légèrement sous la SVOD ({fr(s.moyenne('sat_svod'), 1)}). Les utilisateurs payants sont un peu plus "
         "satisfaits."),
        ("Un risque perçu avant tout juridique.", f"« {risques.iloc[0]['libelle']} » est le risque le plus cité "
         f"({fr(risques.iloc[0]['pct'])} %)."),
        ("Peu d'écarts selon le profil.", "Les différences observées (par exemple, les femmes citent plus souvent "
         "l'offre de films) restent fragiles statistiquement."),
        ("Des conclusions robustes.", "Le redressement modifie les résultats de quelques points au plus."),
    ], y, taille=10)
    encadre(c, "Les 600 personnes interrogées sont toutes des utilisatrices d'IPTV : ces résultats décrivent ces "
               "utilisateurs, pas l'ensemble des Français.", y - 4 * mm)
    pied(c, numero)
    c.showPage()


def page_methode(c, s_tous, contexte, numero):
    debut_page(c, "methode", "08", "Méthode et limites", "Ensemble des 600 répondants")
    df = s_tous.d
    y = HAUT_CONTENU
    y = titre_section(c, "Les données", y)
    y = puces(c, [
        ("Source.", "Étude Arcom / Ifop, questionnaire en ligne, juin 2024. Le fichier public contient les 600 "
         "personnes du sur-échantillon d'utilisateurs d'IPTV."),
        ("Préparation.", "Sélection des questions utiles, codes remplacés par des libellés, notes de satisfaction "
         "ramenées sur 10, questions à choix multiples transformées en oui / non, contrôles de cohérence. Les "
         "réponses libres sur les autres services sont regroupées par mots-clés."),
    ], y, taille=9)
    y = titre_section(c, "Le redressement", y - 2 * mm)
    y = ecrire(c, "L'échantillon compte plus de femmes et de personnes de 35 ans et plus que les utilisateurs "
                  "d'IPTV mesurés par l'Arcom. Chaque répondant reçoit donc un poids : les profils sous-représentés "
                  "comptent un peu plus que 1, les profils sur-représentés un peu moins. Méthode : raking (calage "
                  "itératif sur marges) sur le sexe, l'âge et la CSP.", MARGE, y, LARGEUR) - 3 * mm
    cibles = {"Sexe": ("sexe", {"Homme": 55, "Femme": 45}),
              "Âge": ("age_cal", {"15-24 ans": 30, "25-34 ans": 30, "35-49 ans": 23, "50 ans et +": 17}),
              "CSP": ("csp", {"CSP+": 45, "CSP-": 28, "Inactifs": 27})}
    d = df.assign(age_cal=df["tranche_age"].replace({"50-64 ans": "50 ans et +", "65 ans et +": "50 ans et +"}))
    lignes = []
    for variable, (col, cible) in cibles.items():
        brut = d[col].value_counts(normalize=True) * 100
        red = d.groupby(col)["poids"].sum() / d["poids"].sum() * 100
        for modalite, valeur in cible.items():
            lignes.append([variable if modalite == list(cible)[0] else "", modalite, f"{fr(brut[modalite], 1)} %",
                           f"{fr(red[modalite], 1)} %", f"{valeur} %"])
    y = tableau(c, ["Variable", "Modalité", "Échantillon brut", "Après redressement", "Cible Arcom"], lignes, y,
                [26 * mm, 40 * mm, 36 * mm, 38 * mm, LARGEUR - 140 * mm], alignements=["g", "g", "d", "d", "d"],
                hauteur_ligne=5.6 * mm, taille=8)
    n_eff = df["poids"].sum() ** 2 / (df["poids"] ** 2).sum()
    y = ecrire(c, f"Les poids vont de {fr(df['poids'].min(), 2)} à {fr(df['poids'].max(), 2)}. Après redressement, "
                  f"les 600 répondants « valent » environ {fr(n_eff)} personnes non pondérées (taille efficace). "
                  "Les tests du khi² sont faits sur les effectifs bruts, avec une version prudente qui tient compte "
                  "de la pondération.", MARGE, y, LARGEUR, taille=9)
    y = titre_section(c, "Limites", y - 4 * mm)
    y = puces(c, [
        ("Champ.", "Les résultats décrivent les utilisateurs d'IPTV, pas l'ensemble des Français."),
        ("Redressement partiel.", "Il ne porte que sur le sexe, l'âge et la CSP ; les cibles Arcom concernent les "
         "utilisateurs d'IPTV illicite (n = 582), population très proche mais pas identique."),
        ("Déclaratif.", "Il s'agit de déclarations sur une pratique illicite : une sous-déclaration est possible."),
        ("Petits groupes.", "Avec des filtres, les groupes deviennent petits et les pourcentages fragiles : la marge "
         "d'erreur est rappelée en couverture."),
        ("Questions ouvertes.", "Réponses courtes et peu nombreuses, regroupement par mots-clés approximatif."),
    ], y, taille=8.5)
    y = titre_section(c, "Sources", y - 1 * mm)
    for titre, detail, url in [
        ("Données", "Arcom, « Consommation illicite de contenus audiovisuels en IPTV – 2024 », data.gouv.fr, "
                    "Licence Ouverte 2.0 (crédit : Arcom)", URL_DONNEES),
        ("Cibles du redressement", "Arcom / Ifop, « Consommation audiovisuelle illicite en IPTV », rapport d'étude "
                                   "quantitative, novembre 2024, p. 10", URL_RAPPORT)]:
        y = ecrire(c, [(titre + " : ", "Gras"), (detail, "Texte")], MARGE, y, LARGEUR, taille=8.5) - 0.5 * mm
        c.setFont("Texte", 7.5)
        c.setFillColor(TURQUOISE_FONCE)
        c.drawString(MARGE, y, url)
        largeur_url = pdfmetrics.stringWidth(url, "Texte", 7.5)
        c.linkURL(url, (MARGE, y - 1 * mm, MARGE + largeur_url, y + 3 * mm), relative=0, thickness=0)
        y -= 5.5 * mm
    pied(c, numero)
    c.showPage()


# =============================================================================
# 5. Assemblage
# =============================================================================
def generer_rapport(d, df_complet, dico, ordres, perimetre="Tous les utilisateurs", redresse=True):
    """
    Construit le rapport et renvoie le PDF en octets (à passer à st.download_button).
        d          : répondants sélectionnés par les filtres de l'app
        df_complet : les 600 répondants (pour la conclusion et la méthode)
        dico       : dictionnaire des variables (libellés)
        ordres     : ordre d'affichage des modalités (ORDRES dans app.py)
        perimetre  : description des filtres actifs, ex. « Femmes · 25-34 ans »
        redresse   : True = résultats pondérés, False = bruts
    """
    s = Stats(d, dico, redresse)
    s_tous = Stats(df_complet, dico, redresse)
    contexte = {"perimetre": perimetre, "n_total": len(df_complet), "ordres": ordres,
                "date": date.today().strftime("%d/%m/%Y"),
                "bandeau": f"{perimetre} · {len(d)} répondants · "
                           f"{'résultats redressés' if redresse else 'résultats bruts'}"}
    tampon = BytesIO()
    c = canvas.Canvas(tampon, pagesize=A4, pageCompression=1)
    c.setTitle("La consommation illicite de contenus audiovisuels en IPTV – Rapport de résultats")
    c.setSubject("Étude Arcom / Ifop, juin 2024")
    c.setCreator("Observatoire IPTV 2024 (Streamlit + reportlab)")
    c.showOutline()
    couverture(c, s, contexte)
    sommaire(c, s, contexte)
    page_synthese(c, s, contexte, 3)
    page_profil(c, s, contexte, 4)
    page_usages(c, s, contexte, 5)
    page_motivations(c, s, contexte, 6)
    page_comparaisons(c, s, contexte, 7)
    page_satisfaction(c, s, contexte, 8)
    page_conclusion(c, s_tous, contexte, 9)
    page_methode(c, s_tous, contexte, 10)
    c.save()
    return tampon.getvalue()


if __name__ == "__main__":
    # Test sans Streamlit : python rapport_pdf.py  ->  rapport_test.pdf (tous les répondants, redressé)
    dossier = Path(__file__).resolve().parent / "data" / "propre"
    tous = pd.read_csv(dossier / "data_clean.csv")
    dictionnaire = pd.read_csv(dossier / "dictionnaire_variables.csv")
    for colonne in tous.columns:
        if tous[colonne].dtype == object and set(tous[colonne].dropna().unique()) <= {"True", "False"}:
            tous[colonne] = tous[colonne].map({"True": True, "False": False})
    ordres_test = {"sexe": ["Homme", "Femme"],
                   "tranche_age": ["15-24 ans", "25-34 ans", "35-49 ans", "50-64 ans", "65 ans et +"],
                   "csp": ["CSP+", "CSP-", "Inactifs"],
                   "taille_commune": ["< 5 000 hab.", "5 000-49 999 hab.", "50 000 hab. et +"],
                   "anciennete": ["< 1 an", "1 à 3 ans", "3 à 5 ans", "> 5 ans", "Ne sait pas"],
                   "acces": ["Gratuit, compte perso", "Gratuit, identifiants d'un proche", "Payant, achat unique",
                             "Payant, un abonnement", "Payant, plusieurs abonnements"]}
    Path("rapport_test.pdf").write_bytes(generer_rapport(tous, tous, dictionnaire, ordres_test))
    print("rapport_test.pdf écrit")
