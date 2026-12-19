# Tableau de bord – La consommation illicite de contenus audiovisuels en IPTV (Arcom, 2024)

Projet Python de fin de semestre : un tableau de bord **Streamlit** interactif, pensé pour un public non technique,
construit à partir de l'étude **Arcom / Ifop de juin 2024** publiée sur data.gouv.fr (Licence Ouverte 2.0, crédit : Arcom).

**Application en ligne : <https://etude-iptv-2024.streamlit.app/>**

Source des données : <https://www.data.gouv.fr/datasets/consommation-illicite-de-contenus-audiovisuels-en-iptv-2024>

## Contenu du dossier

| Fichier | Rôle |
|---|---|
| `data/brut/etude_iptv_2024.xlsx` | Réponses brutes (600 utilisateurs d'IPTV × 524 colonnes) |
| `data/brut/datamap.xlsx` | Livre de codes (onglet `TEXTS` : libellés des questions et des réponses) |
| `01_ponderation.ipynb` | Pondération expliquée pas à pas (raking sur le profil Arcom, comparaison avec l'INSEE) |
| `02_analyse.ipynb` | Qualité des données, tris à plat et croisés pondérés, tests du khi², premiers enseignements |
| `clean.py` | Préparation des données pour l'application (sélection, recodages, pondération, sauvegarde) |
| `data/propre/data_clean.csv` | Données prêtes à l'emploi (600 lignes, libellés lisibles, colonne `poids`) |
| `data/propre/dictionnaire_variables.csv` | Libellé et thème de chaque colonne |
| `data/propre/poids.csv` | Poids calculés par `01_ponderation.ipynb` (utilisés par `02_analyse.ipynb`) |
| `app.py` | Application Streamlit |
| `rapport_pdf.py` | Rapport PDF des résultats (appelé par le bouton « Rapport PDF » de l'application) |
| `fonts/` | Polices du rapport PDF (Archivo, Inter, VT323 : Google Fonts, licence SIL Open Font) |
| `.streamlit/config.toml` | Thème sombre de l'application (couleurs, police) |
| `requirements.txt` | Librairies Python nécessaires |

## Lancer l'application

Dans un terminal, depuis le dossier du projet :

```bash
# 1. Créer et activer un environnement Python (une seule fois ; à sauter si le dossier .venv existe déjà)
python3 -m venv .venv
source .venv/bin/activate          # Windows : .venv\Scripts\activate

# 2. Installer les librairies
pip install -r requirements.txt

# 3. Préparer les données (crée data/propre/)
python clean.py

# 4. Lancer le tableau de bord (il s'ouvre dans le navigateur, sinon aller sur http://localhost:8501)
streamlit run app.py
```

L'étape 3 est facultative : si `data/propre/` n'existe pas, `app.py` lance `clean.py` tout seul.
Pour arrêter l'application : `Ctrl + C` dans le terminal.

Pour les notebooks : ouvrir `01_ponderation.ipynb` puis `02_analyse.ipynb` (dans cet ordre) avec le noyau Python
du dossier `.venv`, et faire « Exécuter tout ».

## Ce que fait le tableau de bord

- **Navigation en haut** : les pages sont numérotées comme des chaînes (01 Accueil … 07 Conclusion).
- **Barre de filtres** sous la navigation : le bouton **Filtres** ouvre un panneau (sexe, âge, CSP ; rien de coché =
  tout le monde) avec **Réinitialiser**. Chaque filtre actif apparaît en pastille, un clic dessus le retire.
  La bascule **« Résultats redressés »** passe des chiffres pondérés aux chiffres bruts, et le bouton **CSV**
  télécharge les données filtrées. Les filtres s'appliquent à toutes les pages sauf Méthode et Conclusion.
- **Rapport PDF** : le bouton **Rapport PDF** télécharge un rapport de 10 pages mis en page aux couleurs de
  l'application (couverture, sommaire cliquable, synthèse, profil, usages, motivations, comparaisons et réponses
  libres, satisfaction et risques, conclusion, méthode). Il reprend les filtres actifs et la bascule
  « Résultats redressés », rappelés en couverture avec la marge d'erreur. Pour le tester sans l'application :
  `python rapport_pdf.py` (écrit `rapport_test.pdf`).
- **Marge d'erreur** : affichée sous la barre (à 95 %), avec une alerte quand moins de 50 répondants sont sélectionnés.
- **Lecture** : une phrase sous chaque graphique explique ce qu'il faut en retenir ; elle se met à jour avec les filtres.
- **Questions ouvertes** (page Motivations) : autres services cités, regroupés par mots-clés, et réponses libres.
- **Pages** : Accueil (chiffres clés), Profil des utilisateurs, Usages, Motivations (avec comparaison par profil et
  test du khi²), Satisfaction et risques, Méthode, Conclusion.
- **Graphiques dynamiques** (Plotly) : ils se mettent à jour selon les filtres et les menus de chaque page.

## Méthode

**Nettoyage** (`clean.py`) : sélection des questions utiles ; codes remplacés par des libellés ; 15-17 ans
(1 seul répondant) regroupés avec 18-24 ans ; taille de commune ramenée à 3 classes ; notes de satisfaction
recodées de 1-11 en 0-10 ; questions à choix multiples transformées en oui/non ; réponses libres sur les autres services utilisés regroupées par mots-clés (Netflix, Canal+, applis IPTV…).
Des contrôles arrêtent le script si les données ne sont pas cohérentes (doublons, âges, filtres du questionnaire).

**Pondération** : les 600 répondants sont le **sur-échantillon d'utilisateurs d'IPTV** de l'étude. Ils sont redressés
par **raking** (calage itératif sur marges) sur le profil des utilisateurs d'IPTV illicite publié par l'Arcom :
sexe (55 % d'hommes), âge (15-24 : 30 %, 25-34 : 30 %, 35-49 : 23 %, 50+ : 17 %) et CSP (CSP+ : 45 %, CSP- : 28 %,
inactifs : 27 %). Source : Arcom / Ifop, *Consommation audiovisuelle illicite en IPTV – rapport d'étude quantitative*,
novembre 2024, p. 10 ([rapport en PDF](https://www.arcom.fr/sites/default/files/2024-11/Arcom-Consommation-audiovisuelle-illicite-en-IPTV-2024_0.pdf)). Les poids vont de 0,33 à 2,49 ; taille efficace ≈ 497.

**Tests** : les tests du khi² sont faits sur les effectifs bruts, avec une version « prudente » qui tient compte
de la pondération.

## Limites

- Les résultats décrivent les **utilisateurs d'IPTV**, pas l'ensemble des Français.
- Le redressement porte sur 3 variables seulement (sexe, âge, CSP).
- Les cibles Arcom portent sur les utilisateurs d'IPTV *illicite* (n = 582), une population très proche mais pas
  identique aux 600 répondants.
- Réponses déclaratives sur une pratique illicite : une sous-déclaration est possible.
- Les questions ouvertes sont courtes et peu nombreuses (254 réponses sur les autres services, quelques-unes ailleurs) : regroupement par mots-clés approximatif.
