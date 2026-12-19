"""
app.py — Tableau de bord Streamlit : la consommation illicite de contenus audiovisuels en IPTV
Source : étude Arcom / Ifop, juin 2024 (data.gouv.fr, Licence Ouverte 2.0). Crédit : Arcom.

Lancement (depuis le dossier du projet) :
    python clean.py          # prépare data/propre/ (à refaire seulement si les données brutes changent)
    streamlit run app.py

Design « univers TV » : thème sombre (fichier .streamlit/config.toml), pages numérotées comme des chaînes
dans la barre du haut, filtres regroupés dans une barre « télécommande » juste en dessous.

Organisation du fichier :
    1. Réglages, couleurs et chargement des données
    2. Outils de calcul (pourcentages et moyennes, pondérés ou non)
    3. Outils d'affichage (cartes, barres « guide des programmes », télé…)
    4. Barre « télécommande » (filtres), commune à toutes les pages
    5. Une fonction par page
    6. Navigation
"""
import base64
import html
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st
from scipy.stats import chi2, chi2_contingency

from rapport_pdf import generer_rapport

# =============================================================================
# 1. Réglages, couleurs et chargement des données
# =============================================================================
RACINE = Path(__file__).resolve().parent
PROPRE = RACINE / "data" / "propre"

# Palette (la même que dans .streamlit/config.toml)
TEXTE = "#f2ede4"       # texte principal
GRIS = "#9fb0ba"        # texte secondaire
CORAIL = "#ff8a6b"      # couleur d'accent n°1
TURQUOISE = "#7fc8c0"   # couleur d'accent n°2

st.set_page_config(page_title="Observatoire IPTV 2024", page_icon="📺", layout="wide")

# Ordre d'affichage des modalités (sinon elles s'afficheraient par ordre alphabétique)
ORDRES = {
    "sexe": ["Homme", "Femme"],
    "tranche_age": ["15-24 ans", "25-34 ans", "35-49 ans", "50-64 ans", "65 ans et +"],
    "csp": ["CSP+", "CSP-", "Inactifs"],
    "situation": ["En activité", "Chômeur", "Recherche 1er emploi", "Étudiant", "Au foyer", "Retraité", "Autre"],
    "revenu": ["< 1 000 €", "1 000-1 500 €", "1 500-3 000 €", "3 000-4 500 €", "4 500-7 500 €", "≥ 7 500 €",
               "Ne souhaite pas répondre"],
    "taille_commune": ["< 5 000 hab.", "5 000-49 999 hab.", "50 000 hab. et +"],
    "anciennete": ["< 1 an", "1 à 3 ans", "3 à 5 ans", "> 5 ans", "Ne sait pas"],
    "acces": ["Gratuit, compte perso", "Gratuit, identifiants d'un proche", "Payant, achat unique",
              "Payant, un abonnement", "Payant, plusieurs abonnements"],
}

# Variables de profil proposées dans les menus « comparer selon… »
PROFILS = {"Sexe": "sexe", "Tranche d'âge": "tranche_age", "Catégorie socioprofessionnelle": "csp",
           "Situation professionnelle": "situation", "Revenu du foyer": "revenu",
           "Taille de la commune": "taille_commune"}


@st.cache_data   # les données ne sont lues qu'une fois, pas à chaque clic
def charger_donnees():
    """Lit les données propres (et les crée avec clean.py si elles n'existent pas encore)."""
    if not (PROPRE / "data_clean.csv").exists() or not (PROPRE / "dictionnaire_variables.csv").exists():
        subprocess.run([sys.executable, str(RACINE / "clean.py")], check=True)
    df = pd.read_csv(PROPRE / "data_clean.csv")
    if "autre_service_texte" not in df.columns:      # fichier créé par une ancienne version de clean.py
        subprocess.run([sys.executable, str(RACINE / "clean.py")], check=True)
        df = pd.read_csv(PROPRE / "data_clean.csv")
    dico = pd.read_csv(PROPRE / "dictionnaire_variables.csv")
    # Dans le CSV, les colonnes vrai/faux avec des cases vides sont lues comme du texte : on les remet en booléen
    for col in dico.loc[dico["groupe"].isin(["Usages", "Contenus regardés", "Découverte de l'IPTV",
                                             "Motivations", "Risques perçus", "Autres services cités"]),
                                 "colonne"]:
        if df[col].dtype == object:
            df[col] = df[col].map({"True": True, "False": False, True: True, False: False})
    return df, dico


df, dico = charger_donnees()
LIBELLE = dict(zip(dico["colonne"], dico["libelle"]))   # colonne -> libellé lisible
# Items « résiduels » (Autres, Aucun…, Je ne m'en souviens plus) : non affichés dans les classements
RESIDUELS = {c for c, l in LIBELLE.items() if str(l).startswith(("Autres", "Aucun", "Je ne m"))}

# Styles communs (polices, cartes, barres, télé), injectés une fois pour toutes les pages
st.html("""
<link href="https://fonts.googleapis.com/css2?family=Archivo:wght@700;800&family=Inter:wght@400;500;600&family=VT323&display=swap" rel="stylesheet">
<style>
h1, h2, h3 {font-family: Archivo, Inter, sans-serif !important; font-weight: 800 !important}
.carte {background: #1c2832; border-radius: 16px; padding: 16px 18px; box-sizing: border-box}
.grand {font-family: Archivo, Inter, sans-serif; font-weight: 800; font-size: 34px; line-height: 1.1}
.petit {font-size: 14px; color: #c9d3d9}
.num {font-family: VT323, monospace; font-size: 22px}
.ligne {display: grid; grid-template-columns: minmax(120px, 260px) minmax(0, 1fr); gap: 6px; margin-bottom: 6px}
.etiq {background: #24323d; border-radius: 8px; padding: 10px 12px; font-weight: 600; font-size: 15px}
.piste {background: #17222b; border-radius: 8px}
.barre {min-height: 44px; height: 100%; border-radius: 8px; display: flex; align-items: center; padding: 0 12px;
        box-sizing: border-box; color: #101a22; font-weight: 700; font-size: 15px; white-space: nowrap}
.tele {position: relative; aspect-ratio: 16 / 9; border: 12px solid #2a3843; border-radius: 16px; overflow: hidden;
       background: #0d3b4a}
.pied {width: 30%; height: 14px; background: #2a3843; border-radius: 0 0 10px 10px; margin: 0 auto}
</style>
""")


# =============================================================================
# 2. Outils de calcul
# =============================================================================
def fr(x, decimales=0):
    """Nombre au format français : 12.5 -> « 12,5 »."""
    return f"{x:.{decimales}f}".replace(".", ",")


def poids(d):
    """Poids à utiliser : `poids` si les résultats redressés sont demandés, sinon 1 pour tout le monde."""
    return d["poids"] if st.session_state["redresse"] else pd.Series(1.0, index=d.index)


def pct_oui(d, col):
    """% de « oui » d'une colonne vrai/faux, sur les personnes à qui la question a été posée."""
    sous = d[d[col].notna()]
    w = poids(sous)
    return w[sous[col].astype(bool)].sum() / w.sum() * 100 if len(sous) else np.nan


def repartition(d, col):
    """Répartition (en %) d'une variable qualitative, dans l'ordre logique des modalités."""
    sous = d[d[col].notna()]
    pct = poids(sous).groupby(sous[col]).sum() / poids(sous).sum() * 100
    ordre = [m for m in ORDRES.get(col, sorted(pct.index)) if m in pct.index]
    return pd.DataFrame({"modalite": ordre, "pct": pct.reindex(ordre).values,
                         "n": sous[col].value_counts().reindex(ordre).values})


COULEURS_PARTS = [CORAIL, TURQUOISE, "#f1d38d", "#8fa6c9", "#c9a0d6"]


def barre_repartition(titre, t):
    """Barre horizontale à 100 % : une part colorée par modalité, puis une légende avec tous les noms."""
    lignes = list(zip(t["modalite"], t["pct"], COULEURS_PARTS))
    parts = "".join(
        f'<div title="{m} : {fr(v)} %" style="width:{v}%;background:{c};color:#101a22;padding:6px 8px;'
        f'white-space:nowrap;overflow:hidden;font-weight:700;font-size:13px">{f"{fr(v)} %" if v >= 7 else ""}</div>'
        for m, v, c in lignes)
    legende = "".join(
        f'<span style="margin-right:18px"><span style="display:inline-block;width:10px;height:10px;'
        f'border-radius:3px;background:{c};margin-right:6px"></span>{m} · {fr(v)} %</span>'
        for m, v, c in lignes)
    st.html(f'<div style="margin-bottom:12px"><div class="petit" style="margin-bottom:4px;font-weight:600">{titre}</div>'
            f'<div style="display:flex;border-radius:8px;overflow:hidden">{parts}</div>'
            f'<div class="petit" style="margin-top:6px">{legende}</div></div>')


def moyenne(d, col):
    """Moyenne (pondérée ou non) d'une variable numérique."""
    sous = d[d[col].notna()]
    return np.average(sous[col], weights=poids(sous)) if len(sous) else np.nan


def items_du_groupe(groupe, garder_residuels=False):
    """Colonnes d'une question à choix multiples (ex. toutes les motivations)."""
    cols = dico.loc[dico["groupe"] == groupe, "colonne"].tolist()
    return cols if garder_residuels else [c for c in cols if c not in RESIDUELS]


def classement(d, cols):
    """Tableau % de « oui » par item, trié du plus au moins cité."""
    t = pd.DataFrame({"colonne": cols, "libelle": [LIBELLE[c] for c in cols], "pct": [pct_oui(d, c) for c in cols]})
    return t.sort_values("pct", ascending=False).reset_index(drop=True)


# =============================================================================
# 3. Outils d'affichage
# =============================================================================
def cartes_chiffres(chiffres):
    """Une rangée de cartes « grand chiffre + légende ». chiffres = [(valeur, légende, couleur), …]."""
    for col, (valeur, legende, couleur) in zip(st.columns(len(chiffres)), chiffres):
        col.html(f'<div class="carte"><div class="grand" style="color:{couleur}">{html.escape(valeur)}</div>'
                 f'<div class="petit">{html.escape(legende)}</div></div>')


def barres_guide(t, maximum=None, nb_accent=2):
    """
    Barres horizontales façon « guide des programmes » : numéro + libellé à gauche, barre à droite.
    t : tableau avec les colonnes libelle et pct. Les `nb_accent` premières barres sont en corail.
    """
    maximum = maximum or max(t["pct"].max(), 1)
    lignes = []
    for i, r in t.reset_index(drop=True).iterrows():
        largeur = max(r["pct"] / maximum * 100, 9)          # largeur minimale pour que le chiffre reste lisible
        couleur = CORAIL if i < nb_accent else TURQUOISE
        lignes.append(
            f'<div class="ligne"><div class="etiq"><span class="num" style="color:{GRIS}">{i + 1:02d}</span> '
            f'{html.escape(str(r["libelle"]))}</div><div class="piste"><div class="barre" '
            f'style="width:{largeur:.1f}%;background:{couleur}">{fr(r["pct"])} %</div></div></div>')
    st.html("".join(lignes))


def mise_en_forme(fig, hauteur=380):
    """Applique le thème sombre du tableau de bord à un graphique Plotly."""
    fig.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", height=hauteur,
                      font=dict(family="Inter, sans-serif", color=TEXTE, size=14),
                      margin=dict(l=0, r=10, t=10, b=0), legend_title=None)
    fig.update_xaxes(gridcolor="#24323d", zeroline=False)
    fig.update_yaxes(gridcolor="#24323d", zeroline=False)
    return fig


def rappel_methode():
    """Phrase sous les résultats pour rappeler le mode de calcul."""
    if st.session_state["redresse"]:
        st.caption("Résultats redressés sur le profil des utilisateurs d'IPTV publié par l'Arcom (sexe, âge, CSP). "
                   "Source : Arcom / Ifop, juin 2024.")
    else:
        st.caption("Résultats bruts : chaque répondant compte pour 1. Source : Arcom / Ifop, juin 2024.")


def image_svg(svg, style=""):
    """st.html retire les balises <svg> : on passe donc chaque dessin en image (data URI encodé en base64)."""
    code = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return f'<img alt="" src="data:image/svg+xml;base64,{code}" style="{style}">'


# Petits dessins (SVG) des trois modes d'accès
ICONE_APPLI = ('<svg xmlns="http://www.w3.org/2000/svg" width="48" height="72" viewBox="0 0 64 96" aria-hidden="true"><rect x="6" y="2" width="52" '
               'height="92" rx="10" fill="#2a3843"/><rect x="11" y="12" width="42" height="68" rx="3" fill="#0d3b4a"/>'
               '<path d="M27 36l13 10-13 10z" fill="#ff8a6b"/></svg>')
ICONE_BOITIER = ('<svg xmlns="http://www.w3.org/2000/svg" width="80" height="58" viewBox="0 0 96 70" aria-hidden="true"><rect x="4" y="22" width="88" '
                 'height="30" rx="6" fill="#2a3843"/><rect x="4" y="22" width="88" height="8" rx="4" fill="#33444f"/>'
                 '<circle cx="80" cy="40" r="3" fill="#7fc8c0"/><rect x="14" y="38" width="30" height="4" rx="2" '
                 'fill="#4a5c69"/><path d="M60 8l8 14" stroke="#4a5c69" stroke-width="3"/></svg>')
ICONE_LIEN = ('<svg xmlns="http://www.w3.org/2000/svg" width="60" height="60" viewBox="0 0 80 80" aria-hidden="true"><path d="M32 46a12 12 0 0 1 '
              '0-17l9-9a12 12 0 0 1 17 17l-5 5" fill="none" stroke="#f2ede4" stroke-width="6" stroke-linecap="round"/>'
              '<path d="M48 34a12 12 0 0 1 0 17l-9 9a12 12 0 0 1-17-17l5-5" fill="none" stroke="#f2ede4" '
              'stroke-width="6" stroke-linecap="round"/></svg>')


# Décor de l'écran de télé (ciel et collines stylisés)
DECOR_TELE = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 180" preserveAspectRatio="xMidYMid slice">'
              '<rect width="320" height="180" fill="#0d3b4a"/><circle cx="250" cy="40" r="70" fill="#155566"/>'
              '<path d="M0 140 C 80 110, 160 160, 320 120 L320 180 L0 180z" fill="#0a2e3a"/>'
              '<path d="M0 158 C 90 140, 200 175, 320 150 L320 180 L0 180z" fill="#072530"/></svg>')


def carte_acces(icone, valeur, legende, couleur):
    return (f'<div class="carte" style="display:flex;gap:16px;align-items:center">{image_svg(icone)}<div>'
            f'<div class="grand" style="color:{couleur}">{valeur}</div><div class="petit">{legende}</div></div></div>')


# =============================================================================
# 4. Barre « télécommande » : les filtres, sous la navigation, sur toutes les pages
# =============================================================================
FILTRES = {"sexe": "Sexe", "tranche_age": "Âge", "csp": "CSP"}

# Valeurs de départ (une seule fois par session) : rien de coché = tout le monde, résultats redressés.
# On clique seulement les valeurs qu'on veut garder.
for _col in FILTRES:
    st.session_state.setdefault(f"filtre_{_col}", [])
st.session_state.setdefault("redresse", True)


def reinitialiser():
    for col in FILTRES:
        st.session_state[f"filtre_{col}"] = []
    st.session_state["redresse"] = True


def retirer(col, valeur):
    """Retire une valeur d'un filtre (clic sur sa pastille « ✕ »)."""
    st.session_state[f"filtre_{col}"] = [v for v in st.session_state[f"filtre_{col}"] if v != valeur]


def taille_efficace(d):
    """Nombre de répondants « équivalents » : n si résultats bruts, n réduit par l'effet des poids sinon."""
    w = poids(d)
    return w.sum() ** 2 / (w ** 2).sum() if len(d) else 0


def marge_erreur(d, p=50):
    """Marge d'erreur à 95 % (en points) d'un pourcentage p : 1,96 x racine(p(100-p) / n)."""
    n = taille_efficace(d)
    return 1.96 * np.sqrt(p * (100 - p) / n) if n else np.nan


@st.cache_data(show_spinner=False)   # même sélection = même PDF : il n'est pas refait à chaque clic
def rapport_pdf(filtres, redresse):
    """PDF des résultats pour une sélection. filtres = ((colonne, (valeurs gardées…)), …)."""
    masque = pd.Series(True, index=df.index)
    for col, valeurs in filtres:
        if valeurs:
            masque &= df[col].isin(valeurs)
    morceaux = [f"{FILTRES[col]} : {', '.join(valeurs)}" for col, valeurs in filtres if valeurs]
    perimetre = " · ".join(morceaux) if morceaux else "Tous les utilisateurs"
    return generer_rapport(df[masque], df, dico, ORDRES, perimetre, redresse)


def telecommande():
    """
    Barre de filtres : un bouton « Filtres » ouvre un panneau ; à côté, une pastille par filtre actif
    (cliquer dessus le retire), la bascule redressé / brut, le téléchargement et le nombre de répondants.
    Renvoie les répondants sélectionnés.
    """
    # 1. On calcule d'abord la sélection (rien de coché dans un filtre = tout le monde)
    masque = pd.Series(True, index=df.index)
    for col in FILTRES:
        choix = st.session_state[f"filtre_{col}"] or []
        if choix:
            masque &= df[col].isin(choix)
    selection = df[masque]
    actifs = [(col, v) for col in FILTRES for v in st.session_state[f"filtre_{col}"] or []]

    # 2. Puis on affiche la barre
    with st.container(border=True):
        gauche, milieu, droite = st.columns([1.1, 2.9, 2.9], vertical_alignment="center")
        with gauche.popover(f"Filtres · {len(actifs)} actif{'s' if len(actifs) > 1 else ''}" if actifs
                            else "Filtres", icon=":material/tune:", width="stretch"):
            st.caption("Rien de coché = tout le monde. Cliquez sur les valeurs à garder.")
            for col in FILTRES:
                st.pills(FILTRES[col], ORDRES[col], selection_mode="multi", key=f"filtre_{col}")
            st.button("Réinitialiser", on_click=reinitialiser, icon=":material/restart_alt:")
        with milieu.container(horizontal=True, gap="small"):
            if actifs:
                for col, v in actifs:
                    st.button(v, key=f"retirer_{col}_{v}", on_click=retirer, args=(col, v),
                              icon=":material/close:", help=f"Retirer le filtre « {v} »")
            else:
                st.caption("Tous les répondants · aucun filtre actif")
        with droite.container(horizontal=True, gap="small", horizontal_alignment="right",
                              vertical_alignment="center"):
            st.toggle("Résultats redressés", key="redresse",
                      help="Chaque répondant est pondéré pour que l'échantillon ait le profil (sexe, âge, CSP) "
                           "des utilisateurs d'IPTV mesuré par l'Arcom.")
            st.download_button("CSV", selection.to_csv(index=False).encode("utf-8-sig"),
                               file_name="iptv_donnees_filtrees.csv", mime="text/csv",
                               icon=":material/download:", help="Télécharger les données filtrées (CSV)")
            # Le PDF n'est fabriqué qu'au clic (data = fonction), avec les filtres et la bascule du moment
            filtres = tuple((col, tuple(st.session_state[f"filtre_{col}"] or [])) for col in FILTRES)
            redresse = st.session_state["redresse"]
            st.download_button("Rapport PDF", lambda: rapport_pdf(filtres, redresse),
                               file_name="rapport_iptv_2024.pdf", mime="application/pdf",
                               icon=":material/picture_as_pdf:", type="primary", disabled=selection.empty,
                               help="Télécharger un rapport PDF mis en page (10 pages) des résultats, avec les "
                                    "filtres et le mode de calcul choisis")
    marge = marge_erreur(selection)
    st.html(f'<div class="num" style="color:{TURQUOISE};text-align:right;margin-top:-10px">'
            f'{len(selection)} / {len(df)} répondants sélectionnés'
            + (f' · marge d\'erreur ± {fr(marge)} pts' if len(selection) else '') + '</div>')
    return selection


def verifier(d):
    """Arrête la page si la sélection est vide, prévient si elle est petite (marge d'erreur trop grande)."""
    if len(d) == 0:
        st.warning("Aucun répondant ne correspond à ces filtres : cliquez sur Réinitialiser.")
        st.stop()
    if len(d) < 50:
        st.warning(f"Seulement {len(d)} répondants sélectionnés : un pourcentage de 50 % est précis à "
                   f"± {fr(marge_erreur(d))} points près. Les écarts de quelques points ne sont pas interprétables.",
                   icon=":material/warning:")


def lecture(texte):
    """Phrase de lecture sous un graphique, pour un public non spécialiste."""
    st.html(f'<div style="border-left:3px solid {CORAIL};padding:4px 0 4px 12px;margin:4px 0 18px;'
            f'color:#e6e0d6;font-size:15px"><strong>Lecture :</strong> {texte}</div>')


def sur_dix(p, qui="utilisateurs"):
    """67 % -> « 7 utilisateurs sur 10 »."""
    return f"{round(p / 10)} {qui} sur 10"


# =============================================================================
# 5. Les pages (DFF = répondants sélectionnés par la télécommande, défini en bas du fichier)
# =============================================================================
def page_accueil():
    verifier(DFF)
    gratuit = 100 - pct_oui(DFF, "acces_payant")
    gauche, droite = st.columns([1.25, 1], gap="large")
    gauche.html(f"""
<div class="tele">
  {image_svg(DECOR_TELE, "position:absolute;inset:0;width:100%;height:100%;object-fit:cover")}
  <div style="position:absolute;left:6%;top:10%">
    <div style="font-family:Archivo,Inter,sans-serif;font-weight:800;font-size:clamp(48px,7vw,96px);line-height:.95;color:{CORAIL}">{fr(gratuit)} %</div>
    <div style="font-size:18px;font-weight:600">accèdent à l'IPTV sans payer</div>
  </div>
  <div style="position:absolute;left:4%;right:4%;bottom:7%;background:rgba(7,15,20,.86);border-radius:10px;padding:10px 14px;display:flex;gap:14px;align-items:center">
    <span class="num" style="font-size:28px;color:{CORAIL}">CH 01</span>
    <div style="flex:1;min-width:0"><div style="font-weight:600;font-size:15px">Chiffre clé · étude Arcom / Ifop, juin 2024</div>
    <div style="height:5px;background:#2c3c48;border-radius:3px;margin-top:6px"><div style="height:5px;width:{gratuit:.0f}%;background:{CORAIL};border-radius:3px"></div></div></div>
  </div>
</div>
<div class="pied"></div>""")
    with droite:
        st.title("Profil et pratiques des utilisateurs d'IPTV illicite")
        st.markdown("Résultats de l'enquête Arcom / Ifop menée en juin 2024 auprès de 600 utilisateurs : profil, "
                    "modes d'accès, contenus, motivations et satisfaction. Changez de page avec les chaînes en haut, "
                    "et affinez avec les filtres.")
        a, b = st.columns(2)
        a.html(f'<div class="carte"><div class="grand">{fr(moyenne(DFF, "age"))} ans</div>'
               f'<div class="petit">d\'âge moyen</div></div>')
        b.html(f'<div class="carte"><div class="grand" style="color:{TURQUOISE}">{fr(moyenne(DFF, "sat_iptv"), 1)} / 10'
               f'</div><div class="petit">de satisfaction</div></div>')

    st.header("Modes d'accès à l'IPTV")
    c = st.columns(3)
    c[0].html(carte_acces(ICONE_APPLI, f"{fr(pct_oui(DFF, 'usage_appli'))} %", "une application", CORAIL))
    c[1].html(carte_acces(ICONE_BOITIER, f"{fr(pct_oui(DFF, 'usage_boitier'))} %", "un boîtier ou une clé HDMI",
                          TURQUOISE))
    c[2].html(carte_acces(ICONE_LIEN, f"{fr(pct_oui(DFF, 'usage_liens'))} %", "des liens vers des flux", TEXTE))
    plusieurs = poids(DFF)[DFF["nb_types_acces"] >= 2].sum() / poids(DFF).sum() * 100
    lecture(f"{sur_dix(pct_oui(DFF, 'usage_appli'))} passent par une application. "
            f"Les modes d'accès se cumulent : {fr(plusieurs)} % en combinent au moins deux, d'où un total "
            f"supérieur à 100 %.")

    st.header("Contenus regardés")
    contenus = classement(DFF, items_du_groupe("Contenus regardés"))
    barres_guide(contenus.head(6), maximum=100)
    lecture(f"{fr(contenus['pct'].iloc[0])} % des utilisateurs regardent des {contenus['libelle'].iloc[0].lower()} "
            f"via l'IPTV, au moins de temps en temps : c'est le contenu le plus regardé, devant les "
            f"{contenus['libelle'].iloc[1].lower()} ({fr(contenus['pct'].iloc[1])} %).")
    st.info("Les 600 personnes interrogées sont toutes des utilisatrices d'IPTV : les résultats décrivent ces "
            "utilisateurs, pas l'ensemble des Français.")
    rappel_methode()


def page_profil():
    verifier(DFF)
    st.title("Profil des utilisateurs")
    gauche, droite = st.columns([1, 3], gap="large")
    gauche.html(f'<div class="carte"><div class="grand">{fr(moyenne(DFF, "age"))} ans</div>'
                f'<div class="petit">âge moyen des utilisateurs sélectionnés</div></div>')
    # Une barre empilée par critère : toutes les modalités sont visibles (Homme ET Femme, etc.)
    with droite:
        for titre, col in [("Sexe", "sexe"), ("Âge", "tranche_age"), ("CSP", "csp")]:
            barre_repartition(titre, repartition(DFF, col))
    sexe = repartition(DFF, "sexe").set_index("modalite")["pct"]
    moins_35 = poids(DFF)[DFF["age"] < 35].sum() / poids(DFF).sum() * 100
    lecture(f"{fr(sexe.get('Homme', 0))} % des utilisateurs sont des hommes et {fr(sexe.get('Femme', 0))} % des "
            f"femmes ; {fr(moins_35)} % ont moins de 35 ans.")

    st.subheader("Répartition selon un critère")
    libelle = st.segmented_control("Critère", list(PROFILS), default="Tranche d'âge", key="critere_profil")
    t = repartition(DFF, PROFILS[libelle or "Tranche d'âge"])
    fig = px.bar(t, x="modalite", y="pct", text=t["pct"].map(lambda v: f"{fr(v)} %"),
                 color_discrete_sequence=[CORAIL], hover_data={"n": True})
    fig.update_traces(textposition="outside", cliponaxis=False, marker_cornerradius=6)
    fig.update_layout(xaxis_title=None, yaxis_title="% des répondants")
    st.plotly_chart(mise_en_forme(fig), width="stretch")
    plus_gros = t.loc[t["pct"].idxmax()]
    lecture(f"selon ce critère, le groupe le plus représenté est « {plus_gros['modalite']} », "
            f"avec {fr(plus_gros['pct'])} % des utilisateurs. Survolez une barre pour voir le nombre de répondants.")

    st.subheader("Pyramide des âges")
    largeur = st.slider("Largeur des classes d'âge (années)", 1, 10, 5)
    fig = px.histogram(DFF, x="age", y=poids(DFF), histfunc="sum", color_discrete_sequence=[TURQUOISE])
    fig.update_traces(xbins=dict(size=largeur))
    fig.update_layout(xaxis_title="Âge", yaxis_title="Répondants", bargap=0.08)
    st.plotly_chart(mise_en_forme(fig, 300), width="stretch")
    ordre = DFF["age"].argsort().to_numpy()
    cumul = poids(DFF).to_numpy()[ordre].cumsum()
    mediane = DFF["age"].to_numpy()[ordre][np.searchsorted(cumul, cumul[-1] / 2)]
    lecture(f"la moitié des utilisateurs a moins de {mediane:.0f} ans. Le curseur change la largeur des barres.")
    rappel_methode()


def page_usages():
    verifier(DFF)
    st.title("Usages de l'IPTV")
    gratuit = 100 - pct_oui(DFF, "acces_payant")
    cartes_chiffres([(f"{fr(gratuit)} %", "y accèdent gratuitement", CORAIL),
                     (f"{fr(100 - gratuit)} %", "paient (achat unique ou abonnement)", TURQUOISE),
                     (f"{fr(pct_oui(DFF, 'usage_svod'))} %", "utilisent aussi une plateforme SVOD", TEXTE),
                     (f"{fr(pct_oui(DFF, 'usage_tv_payante'))} %", "ont aussi une TV payante", TEXTE)])
    gauche, droite = st.columns(2, gap="large")
    with gauche:
        st.subheader("Gratuit ou payant")
        acces = repartition(DFF, "acces").rename(columns={"modalite": "libelle"})
        barres_guide(acces, maximum=100)
        lecture(f"{sur_dix(gratuit)} ne paient pas. Le cas le plus fréquent : "
                f"« {acces.loc[acces['pct'].idxmax(), 'libelle']} » ({fr(acces['pct'].max())} %).")
    with droite:
        st.subheader("Ancienneté d'usage")
        t = repartition(DFF, "anciennete")
        fig = px.bar(t, x="modalite", y="pct", text=t["pct"].map(lambda v: f"{fr(v)} %"),
                     color_discrete_sequence=[TURQUOISE])
        fig.update_traces(textposition="outside", cliponaxis=False, marker_cornerradius=6)
        fig.update_layout(xaxis_title=None, yaxis_title="% des répondants")
        st.plotly_chart(mise_en_forme(fig, 330), width="stretch")
        anc = t.set_index("modalite")["pct"]
        plus_un_an = anc.reindex(["1 à 3 ans", "3 à 5 ans", "> 5 ans"]).sum()
        lecture(f"{fr(plus_un_an)} % utilisent l'IPTV depuis plus d'un an : la pratique est installée.")
    st.subheader("Mode de découverte de l'IPTV")
    decouverte = classement(DFF, items_du_groupe("Découverte de l'IPTV"))
    barres_guide(decouverte, maximum=100, nb_accent=1)
    lecture(f"« {decouverte['libelle'].iloc[0]} » : {fr(decouverte['pct'].iloc[0])} % des utilisateurs ont découvert "
            f"l'IPTV ainsi, loin devant les publicités. Plusieurs réponses possibles.")
    st.caption("« Autres » et « Je ne m'en souviens plus » ne sont pas affichés.")
    rappel_methode()


def test_khi2(d, item, profil):
    """
    Test du khi² d'indépendance entre un item vrai/faux et un profil, sur les effectifs BRUTS
    (un test sur des effectifs pondérés serait faussé), avec une version « prudente » qui divise
    le khi² par l'effet de plan dû aux poids (deff = n / taille efficace).
    """
    sous = d[[item, profil, "poids"]].dropna()
    tableau = pd.crosstab(sous[profil], sous[item].astype(bool))
    if tableau.shape[0] < 2 or tableau.shape[1] < 2:
        return None
    stat, p, ddl, theoriques = chi2_contingency(tableau)
    n_eff = sous["poids"].sum() ** 2 / (sous["poids"] ** 2).sum()
    return stat, p, chi2.sf(stat / (len(sous) / n_eff), ddl), (theoriques < 5).mean()


def page_motivations():
    verifier(DFF)
    st.title("Motivations d'usage")
    t = classement(DFF, items_du_groupe("Motivations"))
    st.markdown(f"Aucune motivation ne domine : les cinq premières sont citées par {fr(t['pct'].iloc[4])} à "
                f"{fr(t['pct'].iloc[0])} % des utilisateurs.")
    barres_guide(t, nb_accent=3)
    st.caption("Plusieurs réponses possibles. « Autres » et « Aucune de ces raisons » ne sont pas affichés.")

    st.subheader("Comparer selon le profil")
    c1, c2 = st.columns([1, 2])
    profil = PROFILS[c1.selectbox("Comparer selon", list(PROFILS), key="profil_motiv")]
    choisies = c2.multiselect("Motivations à comparer", t["libelle"].tolist(), default=t["libelle"].tolist()[:3])
    if choisies:
        effectifs = DFF[profil].value_counts()
        lignes = [{"groupe": f"{g} (n = {effectifs[g]})", "motivation": lib,
                   "pct": pct_oui(DFF[DFF[profil] == g], t.loc[t["libelle"] == lib, "colonne"].iloc[0])}
                  for lib in choisies for g in ORDRES[profil] if g in effectifs.index]
        fig = px.bar(pd.DataFrame(lignes), x="groupe", y="pct", color="motivation", barmode="group",
                     color_discrete_sequence=[CORAIL, TURQUOISE, "#f2d38b", "#b3c4cd", "#d99ad6"])
        fig.update_traces(marker_cornerradius=4)
        fig.update_layout(xaxis_title=None, yaxis_title="% citant la motivation",
                          legend=dict(orientation="h", y=-0.25))
        st.plotly_chart(mise_en_forme(fig, 440), width="stretch")
        tab = pd.DataFrame(lignes)
        premiere = tab[tab["motivation"] == choisies[0]]
        haut, bas = premiere.loc[premiere["pct"].idxmax()], premiere.loc[premiere["pct"].idxmin()]
        if haut["pct"] - bas["pct"] < 3:
            lecture(f"« {choisies[0]} » est citée à peu près autant dans tous les groupes "
                    f"(de {fr(bas['pct'])} à {fr(haut['pct'])} %).")
        else:
            lecture(f"« {choisies[0]} » est citée par {fr(haut['pct'])} % du groupe {haut['groupe'].split(' (')[0]} "
                    f"contre {fr(bas['pct'])} % du groupe {bas['groupe'].split(' (')[0]}. "
                    f"Le test du khi² ci-dessous dit si cet écart peut venir du hasard.")
        if (effectifs < 30).any():
            st.caption("Certains groupes comptent moins de 30 répondants : leurs pourcentages sont fragiles.")

    st.subheader("L'écart est-il dû au hasard ? (test du khi²)")
    st.markdown("Le test compare les écarts observés entre groupes à ceux qu'on obtiendrait s'il n'existait "
                "**aucun lien** entre le profil et la motivation. En dessous de 5 %, l'écart n'est pas attribué "
                "au hasard.")
    c1, c2 = st.columns(2)
    motiv = c1.selectbox("Motivation testée", t["libelle"].tolist())
    profil2 = c2.selectbox("Profil testé", list(PROFILS), key="profil_khi2")
    resultat = test_khi2(DFF, t.loc[t["libelle"] == motiv, "colonne"].iloc[0], PROFILS[profil2])
    if resultat is None:
        st.info("Test impossible avec cette sélection (un seul groupe, ou tout le monde répond pareil).")
    else:
        stat, p, p_prudente, part_faibles = resultat
        lire = lambda x: "< 0,001" if x < 0.001 else fr(x, 3)
        cartes_chiffres([(fr(stat, 2), "khi²", TEXTE), (lire(p), "probabilité (p)", TURQUOISE),
                         (lire(p_prudente), "probabilité corrigée de la pondération", CORAIL)])
        if p_prudente < 0.05:
            st.success("Lien significatif : l'écart entre groupes est trop grand pour être dû au seul hasard.")
        elif p < 0.05:
            st.warning("Lien fragile : significatif au test classique, mais plus après correction.")
        else:
            st.info("Pas de lien démontré : les écarts peuvent s'expliquer par le hasard.")
        if part_faibles > 0.2:
            st.warning("Plus de 20 % des effectifs théoriques sont inférieurs à 5 : test peu fiable.")
    st.caption("Test réalisé sur les effectifs bruts. Un lien statistique n'est pas une relation de cause à effet ; "
               "en multipliant les tests, environ un sur vingt ressort significatif par hasard.")

    questions_ouvertes()
    rappel_methode()


def questions_ouvertes():
    """Section « Avec leurs mots » : réponses libres regroupées par mots-clés, puis verbatims."""
    st.header("Avec leurs propres mots")
    st.markdown("Question ouverte : *« En dehors des services mentionnés, quels autres services IPTV utilisez-vous ? »* "
                "Les réponses libres ont été regroupées par mots-clés dans `clean.py`.")
    repondants = DFF[DFF["autre_service_texte"].notna()]
    if len(repondants) < 10:
        st.info("Trop peu de réponses libres dans cette sélection.")
        return
    services = classement(repondants, items_du_groupe("Autres services cités"))
    gauche, droite = st.columns([3, 2], gap="large")
    with gauche:
        barres_guide(services.head(8), nb_accent=2)
        lecture(f"parmi les {len(repondants)} personnes qui ont répondu, {fr(services['pct'].iloc[0])} % citent "
                f"{services['libelle'].iloc[0]}. Des plateformes légales reviennent souvent : pour une partie des "
                f"utilisateurs, la frontière entre IPTV et offres légales semble floue.")
    with droite:
        aucun = pct_oui(repondants, "autre_service_aucun")
        st.html(f'<div class="carte"><div class="grand" style="color:{TURQUOISE}">{len(repondants)}</div>'
                f'<div class="petit">personnes ont répondu à cette question ouverte, dont {fr(aucun)} % pour dire '
                f'qu\'elles n\'utilisent aucun autre service</div></div>')
        st.subheader("Réponses « autre, précisez »")
        verbatims = pd.concat([DFF["motivation_autre_texte"].dropna().map(lambda t: ("Motivation", t)),
                               DFF["decouverte_autre_texte"].dropna().map(lambda t: ("Découverte", t))])
        if verbatims.empty:
            st.caption("Aucune réponse libre dans cette sélection.")
        for theme, texte in verbatims:
            st.html(f'<div class="carte" style="margin-bottom:8px;padding:12px 16px"><div class="petit" '
                    f'style="color:{CORAIL};font-weight:600">{theme}</div><div style="font-style:italic">'
                    f'« {html.escape(str(texte))} »</div></div>')
    st.caption("Réponses libres reproduites telles quelles. Une même personne peut citer plusieurs services.")


def page_satisfaction():
    verifier(DFF)
    st.title("Satisfaction et risques perçus")
    gauche, droite = st.columns(2, gap="large")
    with gauche:
        st.subheader("Satisfaction générale (note sur 10)")
        lignes = []
        for nom, col in [("IPTV", "sat_iptv"), ("SVOD", "sat_svod"), ("TV payante", "sat_tv_payante")]:
            note = moyenne(DFF, col)
            if np.isnan(note):
                continue
            # Une « barre de volume » : 10 crans, allumés jusqu'à la note arrondie
            crans = "".join(f'<span style="flex:1;border-radius:3px;height:{30 + i * 7}%;'
                            f'background:{TURQUOISE if i < round(note) else "#2c3c48"}"></span>' for i in range(10))
            lignes.append(f'<div style="display:grid;grid-template-columns:100px minmax(0,1fr) 54px;gap:12px;'
                          f'align-items:end;margin-bottom:14px"><span>{nom}</span><div style="display:flex;gap:4px;'
                          f'align-items:flex-end;height:38px">{crans}</div><span class="num" style="font-size:26px">'
                          f'{fr(note, 1)}</span></div>')
        st.html('<div class="carte">' + "".join(lignes) + '</div>')
        lecture(f"les utilisateurs donnent en moyenne {fr(moyenne(DFF, 'sat_iptv'), 1)} / 10 à l'IPTV, contre "
                f"{fr(moyenne(DFF, 'sat_svod'), 1)} aux plateformes SVOD et {fr(moyenne(DFF, 'sat_tv_payante'), 1)} "
                f"à la TV payante.")
        st.caption("Chaque note est donnée par les utilisateurs du service concerné : les groupes diffèrent.")
    with droite:
        st.subheader("Satisfaction IPTV selon le profil")
        choix = {**PROFILS, "Accès gratuit ou payant": "acces_payant"}
        profil = choix[st.selectbox("Comparer selon", list(choix), key="profil_sat")]
        groupes = ORDRES.get(profil, [False, True])
        g = pd.DataFrame([{"groupe": {True: "Payant", False: "Gratuit"}.get(x, x),
                           "note": moyenne(DFF[DFF[profil] == x], "sat_iptv")}
                          for x in groupes if (DFF[profil] == x).any()])
        fig = px.bar(g, x="groupe", y="note", text=g["note"].map(lambda v: fr(v, 1)),
                     color_discrete_sequence=[TURQUOISE])
        fig.update_traces(textposition="outside", marker_cornerradius=6)
        fig.update_layout(yaxis_range=[0, 10], xaxis_title=None, yaxis_title="Note moyenne IPTV")
        st.plotly_chart(mise_en_forme(fig, 320), width="stretch")
        if len(g) >= 2:
            ecart = g["note"].max() - g["note"].min()
            lecture(f"{fr(ecart, 1)} point d'écart entre le groupe le plus satisfait "
                    f"({g.loc[g['note'].idxmax(), 'groupe']}) et le moins satisfait "
                    f"({g.loc[g['note'].idxmin(), 'groupe']}).")

    st.subheader("Risques perçus")
    risques = classement(DFF, items_du_groupe("Risques perçus", garder_residuels=True))
    barres_guide(risques, maximum=100)
    aucun = risques.loc[risques["libelle"].str.startswith("Aucun"), "pct"]
    premier = risques[~risques["libelle"].str.startswith("Aucun")].iloc[0]
    nature = "juridique : " if premier["libelle"].startswith("Être sanctionné") else ""
    lecture(f"le risque le plus cité est {nature}« {premier['libelle']} » ({fr(premier['pct'])} %)"
            + (f" ; {fr(aucun.iloc[0])} % ne voient aucun de ces risques." if len(aucun) else "."))
    st.caption("Plusieurs réponses possibles. Le risque électrique n'est demandé qu'aux utilisateurs de boîtier.")
    rappel_methode()


def page_methode():
    st.title("Méthode")
    st.subheader("Les données")
    st.markdown(
        "- Étude **Arcom / Ifop**, questionnaire en ligne, **juin 2024**. Le fichier public contient les "
        "**600 personnes du sur-échantillon d'utilisateurs d'IPTV**.\n"
        "- Préparation par `clean.py` : sélection des questions utiles, codes remplacés par des libellés, notes de "
        "satisfaction ramenées de 1-11 à 0-10, questions à choix multiples transformées en oui/non, contrôles de "
        "cohérence. Les réponses libres sur les autres services utilisés sont regroupées par mots-clés "
        "(Netflix, Canal+, applis IPTV…) ; les autres réponses libres sont affichées telles quelles.")
    st.subheader("Le redressement")
    st.markdown(
        "L'échantillon compte **plus de femmes et de personnes de 35 ans et plus** que les utilisateurs d'IPTV "
        "mesurés par l'Arcom. Chaque répondant reçoit donc un **poids** : les profils sous-représentés comptent un "
        "peu plus que 1, les profils sur-représentés un peu moins. Méthode : **raking** (calage sur marges).")
    cibles = {"Sexe": ("sexe", {"Homme": 55, "Femme": 45}),
              "Âge": ("age_cal", {"15-24 ans": 30, "25-34 ans": 30, "35-49 ans": 23, "50 ans et +": 17}),
              "CSP": ("csp", {"CSP+": 45, "CSP-": 28, "Inactifs": 27})}
    d = df.assign(age_cal=df["tranche_age"].replace({"50-64 ans": "50 ans et +", "65 ans et +": "50 ans et +"}))
    lignes = []
    for variable, (col, cible) in cibles.items():
        brut = d[col].value_counts(normalize=True) * 100
        redresse = d.groupby(col)["poids"].sum() / d["poids"].sum() * 100
        for modalite, valeur in cible.items():
            lignes.append({"Variable": variable, "Modalité": modalite, "Échantillon brut (%)": round(brut[modalite], 1),
                           "Après redressement (%)": round(redresse[modalite], 1), "Cible Arcom (%)": valeur})
    st.dataframe(pd.DataFrame(lignes), hide_index=True, width="stretch")
    n_eff = df["poids"].sum() ** 2 / (df["poids"] ** 2).sum()
    st.markdown(f"Les poids vont de **{fr(df['poids'].min(), 2)}** à **{fr(df['poids'].max(), 2)}**. "
                f"Après redressement, les 600 répondants « valent » environ **{fr(n_eff)}** personnes non pondérées.")
    st.caption("Source des cibles : Arcom / Ifop, « Consommation audiovisuelle illicite en IPTV », rapport d'étude "
               "quantitative, novembre 2024, p. 10 (profil des utilisateurs d'IPTV illicite, n = 582). "
               "Les filtres ne s'appliquent pas à cette page.")
    st.subheader("Limites")
    st.markdown(
        "- Les résultats décrivent les **utilisateurs d'IPTV**, pas l'ensemble des Français.\n"
        "- Le redressement ne porte que sur le sexe, l'âge et la CSP.\n"
        "- Il s'agit de **déclarations** sur une pratique illicite : une sous-déclaration est possible.\n"
        "- Avec des filtres, les groupes deviennent petits : les pourcentages sont alors fragiles. La **marge "
        "d'erreur** affichée sous la barre de filtres (à 95 %, pour un pourcentage de 50 %) l'indique ; une alerte "
        "apparaît sous 50 répondants.")
    st.subheader("Sources")
    st.markdown(
        "- **Données** : Arcom, *Consommation illicite de contenus audiovisuels en IPTV – 2024*, jeu de données "
        "publié sur data.gouv.fr (Licence Ouverte 2.0, crédit : Arcom) : "
        "[voir le jeu de données](https://www.data.gouv.fr/datasets/consommation-illicite-de-contenus-audiovisuels-en-iptv-2024).\n"
        "- **Cibles du redressement** : Arcom / Ifop, *Consommation audiovisuelle illicite en IPTV*, rapport d'étude "
        "quantitative, novembre 2024, p. 10 : [lire le rapport (PDF)](https://www.arcom.fr/sites/default/files/2024-11/Arcom-Consommation-audiovisuelle-illicite-en-IPTV-2024_0.pdf).\n"
        "- Le rapport fait partie du **bilan 2024 de l'Arcom sur la lutte contre le piratage** : "
        "[page de l'Arcom](https://www.arcom.fr/se-documenter/etudes-et-donnees/etudes-bilans-et-rapports-de-larcom/bilan-2024-de-larcom-sur-la-lutte-contre-le-piratage).")


def page_conclusion():
    st.title("Conclusion")
    st.caption("Chiffres calculés sur les 600 répondants : les filtres ne s'appliquent pas à cette page.")
    motiv = classement(df, items_du_groupe("Motivations"))
    risques = classement(df, items_du_groupe("Risques perçus"))
    gratuit = 100 - pct_oui(df, "acces_payant")
    cartes_chiffres([(f"{fr(moyenne(df, 'age'))} ans", "âge moyen des utilisateurs", TEXTE),
                     (f"{fr(gratuit)} %", "accèdent à l'IPTV gratuitement", CORAIL),
                     (f"{fr(moyenne(df, 'sat_iptv'), 1)} / 10", "satisfaction moyenne", TURQUOISE)])
    st.markdown(f"""
- **Un public jeune et souvent multi-équipé.** L'âge moyen est de {fr(moyenne(df, 'age'))} ans. Application, boîtier
  et liens sont souvent combinés.
- **Un usage majoritairement gratuit.** {fr(gratuit)} % des utilisateurs ne paient pas, souvent grâce aux
  identifiants d'un proche ; le bouche-à-oreille est le premier mode de découverte.
- **Des motivations dispersées.** La plus citée (« {motiv.iloc[0]['libelle']} », {fr(motiv.iloc[0]['pct'])} %)
  devance à peine la gratuité, la limitation des abonnements et l'offre de films et de séries.
- **Une satisfaction moyenne.** {fr(moyenne(df, 'sat_iptv'), 1)} / 10 pour l'IPTV, au niveau de la TV payante et
  légèrement sous la SVOD ({fr(moyenne(df, 'sat_svod'), 1)}). Les utilisateurs payants sont un peu plus satisfaits.
- **Un risque perçu avant tout juridique.** « {risques.iloc[0]['libelle']} » est le risque le plus cité
  ({fr(risques.iloc[0]['pct'])} %).
- **Peu d'écarts selon le profil.** Les différences observées (par exemple, les femmes citent plus souvent l'offre
  de films) restent fragiles statistiquement.
- **Des conclusions robustes.** Le redressement modifie les résultats de quelques points au plus.
""")
    rappel_methode()


# =============================================================================
# 6. Navigation : pages numérotées comme des chaînes, en haut ; télécommande juste en dessous
# =============================================================================
navigation = st.navigation([
    st.Page(page_accueil, title="01 Accueil", default=True, url_path="accueil"),
    st.Page(page_profil, title="02 Profil", url_path="profil"),
    st.Page(page_usages, title="03 Usages", url_path="usages"),
    st.Page(page_motivations, title="04 Motivations", url_path="motivations"),
    st.Page(page_satisfaction, title="05 Satisfaction", url_path="satisfaction"),
    st.Page(page_methode, title="06 Méthode", url_path="methode"),
    st.Page(page_conclusion, title="07 Conclusion", url_path="conclusion"),
], position="top")
DFF = telecommande()     # la télécommande est affichée sur toutes les pages et garde ses réglages
navigation.run()
