# Suivi cabinet

Logiciel interne de pilotage du cabinet : portefeuille et rentabilité par
collaborateur, rentabilité par dossier et par mission, suivi des échéances
fiscales et juridiques. Les temps et la facturation viennent des exports Excel
de Cegid Quadra ; rien n'est ressaisi.

## Fonctions

| Écran | Associé | Collaborateur |
|---|---|---|
| Tableau de bord du cabinet (KPI, par collaborateur, par mission, alertes) | oui | non |
| Suivi d'un collaborateur (portefeuille, heures, coût horaire, marge, échéances) | tous | le sien |
| Rentabilité par dossier | tous les dossiers | son portefeuille |
| Détail d'un dossier | avec heures et coût par collaborateur | heures par mission seulement |
| Échéances (retards, 45 jours, année, traitées) | toutes, génération annuelle | son portefeuille |
| Imports | temps, facturation, liste des dossiers | ses propres temps |
| Paramétrage (structures, collaborateurs et coûts, missions, codes) | oui | non |

## Cycle mensuel

1. Chaque collaborateur exporte de Quadra BUREAU son **Journal des Temps résumé**
   du mois (Excel) et le dépose dans *Imports*.
2. L'associé dépose le **Journal des ventes en euros** du mois de chaque
   structure (Quadra Gestion Interne).
3. Contrôle automatique : le total des lignes lues doit égaler le total de
   l'export, sinon l'import est refusé. Redéposer la même période remplace
   l'import précédent ; une période qui en chevauche une autre est refusée.
4. Les nouveaux dossiers, codes tâches ou comptes apparus sont signalés sur le
   tableau de bord, pour leur affecter un responsable ou une mission.

Une fois par an : renseigner le coût employeur de chaque collaborateur, puis
*Échéances → Générer les échéances* pour l'année.

## Méthode de calcul

- **Honoraires** : HT honoraires des factures de la période, hors comptes
  « exclus du CA » (débours 467…), avoirs déduits.
- **Heures productives** : heures sur un dossier client (non interne) avec un
  code tâche dont la mission n'est pas interne (08 gestion interne et
  R12 formation par défaut). Le secrétariat (02) compte pour le dossier sur
  lequel il est pointé ; sur un dossier interne du cabinet, il reste interne.
- **Coût horaire** : coût employeur annuel × (mois déposés / 12) ÷ heures
  productives. Tout le coût salarial est réparti sur les heures facturables.
- **Marge** = honoraires − Σ heures × coût horaire. C'est une *marge sur coût
  salarial direct* : frais de structure et rémunération des associés ne sont
  pas déduits.
- **Période** : année civile, en cumul (la facturation trimestrielle ou annuelle
  rend un calcul mensuel trompeur).

## Échéances

Générées à partir du régime TVA, de l'imposition (IS/IR), de la date de
clôture et de la forme juridique de chaque dossier ; règles et références dans
`pilotage/echeances.py`. **Règles générales simplifiées, à contrôler chaque
année avec le calendrier fiscal officiel** ; les délais supplémentaires de
télédéclaration ne sont pas ajoutés. Toute échéance peut être marquée « non
applicable ». La génération ne modifie jamais une échéance existante.

## Lancer en local

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py donnees_demo   # données FICTIVES ; comptes associe, collab1..3
python manage.py runserver
```

Mot de passe de démonstration : `demo-cabinet-2026`. Tests : `python manage.py test pilotage`.

## Mise en production (hébergeur PaaS français, ex. Scalingo ou Clever Cloud)

1. Créer l'application et une base PostgreSQL (la variable `DATABASE_URL` est
   fournie par l'hébergeur).
2. Définir les variables : `DJANGO_DEBUG=0`, `DJANGO_SECRET_KEY` (longue et
   aléatoire), `DJANGO_ALLOWED_HOSTS=<domaine>`,
   `DJANGO_CSRF_TRUSTED_ORIGINS=https://<domaine>`.
3. Déployer ce dossier ; le `Procfile` lance gunicorn et applique les migrations.
4. `python manage.py createsuperuser`, puis dans le paramétrage : structures
   (n° de dossier Quadra en tête du journal des ventes), collaborateurs
   (initiales Quadra, compte utilisateur, coût employeur), dossiers internes du
   cabinet (case « interne »).
5. RGPD : signer l'accord de sous-traitance (DPA) de l'hébergeur, inscrire le
   traitement au registre, choisir une durée de conservation.

**Ne jamais versionner d'export réel** : les fichiers `.xlsx` sont exclus par
`.gitignore`, les tests utilisent de faux exports (`pilotage/fabrique.py`).
