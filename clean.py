"""
clean.py — Préparation des données de l'étude Arcom / Ifop « Consommation audiovisuelle illicite en IPTV » (2024)

Lancement (depuis le dossier du projet) :
    python clean.py

Entrées  : data/brut/etude_iptv_2024.xlsx   (réponses brutes : 600 répondants, 524 colonnes)
           data/brut/datamap.xlsx           (livre de codes, onglet TEXTS)
Sorties  : data/propre/data_clean.csv            (1 ligne = 1 répondant, colonnes lisibles + poids)
           data/propre/dictionnaire_variables.csv (libellé de chaque colonne, pour l'application)

Le script suit 4 blocs :
    1. Charger le brut et garder les colonnes utiles
    2. Recoder (codes -> libellés lisibles)
    3. Pondérer (raking sur le profil des utilisateurs d'IPTV publié par l'Arcom)
    4. Sauvegarder

Les explications détaillées (choix des cibles, comparaison avec l'INSEE, tests) sont dans
01_ponderation.ipynb et 02_analyse.ipynb.
"""
from pathlib import Path

import pandas as pd

# Chemins (relatifs au dossier du script, pour que ça marche d'où qu'on le lance)
RACINE = Path(__file__).resolve().parent
BRUT = RACINE / "data" / "brut" / "etude_iptv_2024.xlsx"
DATAMAP = RACINE / "data" / "brut" / "datamap.xlsx"
SORTIE = RACINE / "data" / "propre"


# =============================================================================
# BLOC 1 — Charger le brut et garder les colonnes utiles
# =============================================================================
df = pd.read_excel(BRUT).copy()          # .copy() : on ne modifie jamais le brut
textes = pd.read_excel(DATAMAP, sheet_name="TEXTS")
print(f"Fichier brut : {df.shape[0]} lignes x {df.shape[1]} colonnes")


def libelles(variable):
    """{code: libellé} d'une variable, lu dans l'onglet TEXTS du livre de codes."""
    lignes = textes[(textes["NAME"] == variable) & (textes["TYPE"] == "LABEL")]
    return dict(zip(lignes["CODE"].astype(int), lignes["FR:L"].astype(str).str.strip()))


# Questions à choix multiples : (question, préfixe de nos colonnes, groupe affiché dans le dashboard)
# Dans le brut, la colonne Qx_n vaut n si l'item est coché, 0 sinon.
CHOIX_MULTIPLES = [
    ("Q4", "contenu", "Contenus regardés"),
    ("Q16", "decouverte", "Découverte de l'IPTV"),
    ("Q18", "motivation", "Motivations"),
    ("Q32", "risque", "Risques perçus"),
]

# Colonnes brutes gardées : profil, usages, satisfaction, ancienneté, mode d'accès + items des choix multiples
COLONNES_SIMPLES = [
    "SEXE", "AGE", "RAGE2", "PI1", "RS3", "RS5", "TAILCOM",                       # profil
    "UtilisentIPTVapplioulog", "UtilisentIPTVboitier", "UtilisentIPTVliens",      # types d'accès IPTV
    "UtilisentTVpayante", "UtilisentSVOD",                                         # autres services
    "Q12_r1", "Q12_r2", "Q12_r3",                                                  # satisfaction
    "Q21", "Q29",                                                                  # ancienneté, gratuit/payant
]
colonnes_items = [f"{q}_{code}" for q, _, _ in CHOIX_MULTIPLES for code in libelles(q)]
# Questions ouvertes (« autre, précisez ») gardées pour l'application :
#   Q11_1..5_other : autres services IPTV cités (jusqu'à 5 réponses libres par personne)
#   Q16_10_other   : autre façon de découvrir l'IPTV ; Q18_14_other : autre motivation
COLONNES_OUVERTES = [f"Q11_{i}_other" for i in range(1, 6)] + ["Q16_10_other", "Q18_14_other"]
df = df[COLONNES_SIMPLES + colonnes_items + COLONNES_OUVERTES]
print(f"Colonnes gardées : {df.shape[1]}")

# Contrôles rapides : le script s'arrête (AssertionError) si les données ne sont pas comme prévu
assert not df.duplicated().any(), "Il y a des lignes en double"
assert df["AGE"].between(15, 100).all(), "Âge hors de 15-100 ans"
for c in ["Q12_r1", "Q12_r2", "Q12_r3"]:
    assert df[c].dropna().between(1, 11).all(), f"{c} : codes hors de 1 à 11"
# Les notes TV payante / SVOD ne sont remplies que pour les utilisateurs de ces services
assert (df["Q12_r1"].notna() == (df["UtilisentTVpayante"] == 1)).all()
assert (df["Q12_r2"].notna() == (df["UtilisentSVOD"] == 1)).all()


# =============================================================================
# BLOC 2 — Recoder : codes -> libellés lisibles
# =============================================================================
data = pd.DataFrame(index=df.index)
data["id"] = df.index + 1                 # identifiant 1 à 600 (le brut n'en a pas)

# Le dictionnaire des variables se remplit au fur et à mesure : (colonne, libellé, groupe, source brute)
DICO = [("id", "Identifiant du répondant", "Identifiant", "")]

# --- Profil ---------------------------------------------------------------------------
data["sexe"] = df["SEXE"].map({1: "Homme", 2: "Femme"})
data["age"] = df["AGE"]
# Tranches d'âge : 15-17 ans (1 seul répondant) fusionné dans 18-24 ans
data["tranche_age"] = df["RAGE2"].replace({1: 2}).map(
    {2: "15-24 ans", 3: "25-34 ans", 4: "35-49 ans", 5: "50-64 ans", 6: "65 ans et +"})
data["csp"] = df["PI1"].map({1: "CSP+", 2: "CSP-", 3: "Inactifs"})
data["situation"] = df["RS3"].map({1: "En activité", 2: "Chômeur", 3: "Retraité", 4: "Recherche 1er emploi",
                                   5: "Étudiant", 6: "Au foyer", 7: "Autre"})
data["revenu"] = df["RS5"].map({1: "< 1 000 €", 2: "1 000-1 500 €", 3: "1 500-3 000 €", 4: "3 000-4 500 €",
                                5: "4 500-7 500 €", 6: "≥ 7 500 €", 7: "Ne souhaite pas répondre"})
# Taille de commune : 12 classes -> 3 ; le code 12 (« non renseigné ») devient vide
data["taille_commune"] = pd.cut(df["TAILCOM"].where(df["TAILCOM"] != 12), bins=[0, 4, 9, 11],
                                labels=["< 5 000 hab.", "5 000-49 999 hab.", "50 000 hab. et +"])
DICO += [
    ("sexe", "Sexe", "Profil", "SEXE"),
    ("age", "Âge (années)", "Profil", "AGE"),
    ("tranche_age", "Tranche d'âge", "Profil", "RAGE2"),
    ("csp", "Catégorie socioprofessionnelle", "Profil", "PI1"),
    ("situation", "Situation professionnelle", "Profil", "RS3"),
    ("revenu", "Revenu net mensuel du foyer", "Profil", "RS5"),
    ("taille_commune", "Taille de la commune", "Profil", "TAILCOM"),
]

# --- Usages : 1 = oui, 2 = non -> True / False ----------------------------------------
USAGES = {
    "usage_appli": ("UtilisentIPTVapplioulog", "Utilise une application / un logiciel IPTV"),
    "usage_boitier": ("UtilisentIPTVboitier", "Utilise un boîtier / une clé HDMI IPTV"),
    "usage_liens": ("UtilisentIPTVliens", "Utilise des liens vers des flux IPTV"),
    "usage_tv_payante": ("UtilisentTVpayante", "Utilise une TV payante"),
    "usage_svod": ("UtilisentSVOD", "Utilise une plateforme de SVOD"),
}
for col, (brut, lib) in USAGES.items():
    data[col] = df[brut] == 1
    DICO.append((col, lib, "Usages", brut))

data["nb_types_acces"] = data[["usage_appli", "usage_boitier", "usage_liens"]].sum(axis=1)
data["anciennete"] = df["Q21"].map({1: "< 1 an", 2: "1 à 3 ans", 3: "3 à 5 ans", 4: "> 5 ans", 5: "Ne sait pas"})
data["acces"] = df["Q29"].map({1: "Gratuit, compte perso", 2: "Gratuit, identifiants d'un proche",
                               3: "Payant, achat unique", 4: "Payant, un abonnement",
                               5: "Payant, plusieurs abonnements"})
data["acces_payant"] = df["Q29"] >= 3                     # codes 3, 4, 5 = payant
DICO += [
    ("nb_types_acces", "Nombre de types d'accès IPTV utilisés (0 à 3)", "Usages", "Utilisent*"),
    ("anciennete", "Ancienneté d'usage de l'IPTV", "Usages", "Q21"),
    ("acces", "Mode d'accès à l'IPTV", "Usages", "Q29"),
    ("acces_payant", "Accès payant à l'IPTV", "Usages", "Q29"),
]

# --- Satisfaction : codes 1..11 -> notes 0..10 ------------------------------------------
for col, brut, lib in [("sat_tv_payante", "Q12_r1", "Satisfaction TV payante (0 à 10)"),
                       ("sat_svod", "Q12_r2", "Satisfaction SVOD (0 à 10)"),
                       ("sat_iptv", "Q12_r3", "Satisfaction IPTV (0 à 10)")]:
    data[col] = df[brut] - 1
    DICO.append((col, lib, "Satisfaction", brut))

# --- Choix multiples -> une colonne True/False par item -------------------------------------
for q, prefixe, groupe in CHOIX_MULTIPLES:
    for code, libelle in libelles(q).items():
        col = f"{prefixe}_{code:02d}"
        brut = df[f"{q}_{code}"]
        # True si coché ; vide (NaN) si la question n'a pas été posée (cas de Q32_2, réservé aux boîtiers)
        data[col] = (brut == code).where(brut.notna())
        libelle = libelle.replace("Les services IPTV ", "").replace("donnent accès à ", "Accès à ")
        DICO.append((col, libelle[:1].upper() + libelle[1:], groupe, f"{q}_{code}"))

# --- Questions ouvertes ---------------------------------------------------------------------
# Q11 « Quels autres services IPTV utilisez-vous ? » : réponses libres, souvent mal orthographiées.
# On les regroupe par mots-clés (en minuscules) : une colonne True/False par famille de services.
textes_q11 = (df[[f"Q11_{i}_other" for i in range(1, 6)]].fillna("").astype(str)
              .apply(lambda ligne: " | ".join(t.strip() for t in ligne if t.strip()), axis=1).str.lower())
FAMILLES_SERVICES = {
    "netflix": ("Netflix", r"netf?li?x"),
    "amazon": ("Amazon Prime Video", r"amazon|prime"),
    "disney": ("Disney+", r"disne"),
    "canal": ("Canal+", r"cana"),
    "molotov": ("Molotov", r"molotov"),
    "chaines_tv": ("Chaînes et replay (TF1, M6, France TV…)", r"tf1|m6|france ?tv|france\.tv|arte|6play"),
    "fai": ("Box internet (SFR, Free, Orange, Bouygues)", r"sfr|free|orange|bouygues"),
    "appli_iptv": ("Applis et listes IPTV (Smarters, Kodi, IPTV…)", r"iptv|smarter|kodi|iron|m3u"),
    "autres_plateformes": ("Autres plateformes (YouTube, Rakuten, Pluto TV, OCS…)",
                           r"you ?tu|rakuten|pluto|plex|ocs|mubi|paramount|apple"),
    "aucun": ("Aucun autre service", r"^(?:aucun|aucune|rien|non|pas|nsp|je ne sais|j.utilise pas)"),
}
for cle, (libelle, motif) in FAMILLES_SERVICES.items():
    col = f"autre_service_{cle}"
    data[col] = textes_q11.str.contains(motif, regex=True)
    DICO.append((col, libelle, "Autres services cités", "Q11_*_other"))
data["autre_service_texte"] = textes_q11.replace("", pd.NA)
data["decouverte_autre_texte"] = df["Q16_10_other"].astype("string").str.strip().replace("", pd.NA)
data["motivation_autre_texte"] = df["Q18_14_other"].astype("string").str.strip().replace("", pd.NA)
DICO += [
    ("autre_service_texte", "Autres services IPTV cités (texte libre)", "Questions ouvertes", "Q11_*_other"),
    ("decouverte_autre_texte", "Autre façon de découvrir l'IPTV (texte libre)", "Questions ouvertes", "Q16_10_other"),
    ("motivation_autre_texte", "Autre motivation (texte libre)", "Questions ouvertes", "Q18_14_other"),
]


# =============================================================================
# BLOC 3 — Pondérer (raking)
# =============================================================================
# Les 600 répondants sont le sur-échantillon d'utilisateurs d'IPTV de l'étude : on les cale sur le profil
# des utilisateurs d'IPTV illicite publié par l'Arcom (rapport 2024, p. 10, n = 582).
# Détails et comparaison avec l'INSEE : voir 01_ponderation.ipynb.
calage = pd.DataFrame({
    "SEXE": df["SEXE"],
    "AGE_CAL": df["RAGE2"].replace({1: 2, 6: 5}),   # 4 tranches de l'Arcom : 15-24, 25-34, 35-49, 50+
    "PI1": df["PI1"],
})
CIBLES = {
    "SEXE":    {1: 55, 2: 45},                      # Homme, Femme
    "AGE_CAL": {2: 30, 3: 30, 4: 23, 5: 17},        # 15-24, 25-34, 35-49, 50 ans et +
    "PI1":     {1: 45, 2: 28, 3: 27},               # CSP+, CSP-, Inactifs (retraités 7 + autres 20)
}


def raking(donnees, cibles, max_iter=100, tol=1e-6):
    """Ajuste les poids variable par variable jusqu'à retrouver toutes les cibles. Renvoie des poids de moyenne 1."""
    w = pd.Series(1.0, index=donnees.index)                     # départ : tout le monde vaut 1
    for _ in range(max_iter):
        for variable, cible in cibles.items():
            actuel = w.groupby(donnees[variable]).sum() / w.sum()   # proportion pondérée actuelle
            facteur = (pd.Series(cible) / 100) / actuel             # > 1 si sous-représenté
            w = w * donnees[variable].map(facteur)                  # chacun reçoit le facteur de sa modalité
        ecart = max((w.groupby(donnees[v]).sum() / w.sum() - pd.Series(c) / 100).abs().max()
                    for v, c in cibles.items())
        if ecart < tol:
            break
    else:
        raise RuntimeError("Le raking n'a pas convergé")
    return w / w.mean()


data["poids"] = raking(calage, CIBLES)
DICO.append(("poids", "Poids de redressement (calage Arcom sur sexe, âge, CSP)", "Pondération", "SEXE, RAGE2, PI1"))

# Contrôles des poids
n_eff = data["poids"].sum() ** 2 / (data["poids"] ** 2).sum()   # taille efficace de Kish
assert abs(data["poids"].sum() - len(data)) < 1e-6, "La somme des poids doit valoir le nombre de répondants"
assert data["poids"].between(0.3, 3).all(), "Poids hors de la zone 0,3 - 3 : revoir les cibles"
print(f"Poids : min {data['poids'].min():.2f}, max {data['poids'].max():.2f}, taille efficace {n_eff:.0f}")


# =============================================================================
# BLOC 4 — Sauvegarder
# =============================================================================
SORTIE.mkdir(parents=True, exist_ok=True)
data.to_csv(SORTIE / "data_clean.csv", index=False, encoding="utf-8-sig")   # utf-8-sig : accents OK dans Excel
dico = pd.DataFrame(DICO, columns=["colonne", "libelle", "groupe", "source_brute"])
dico.to_csv(SORTIE / "dictionnaire_variables.csv", index=False, encoding="utf-8-sig")

assert len(dico) == data.shape[1], "Chaque colonne doit avoir sa ligne dans le dictionnaire"
print(f"OK : data_clean.csv ({data.shape[0]} lignes x {data.shape[1]} colonnes) et dictionnaire_variables.csv "
      f"écrits dans {SORTIE.relative_to(RACINE)}/")
