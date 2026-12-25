"""Charge des données de démonstration FICTIVES, en passant par les vrais
imports (faux exports au format Quadra) pour tester la chaîne complète.

    python manage.py donnees_demo

Crée les comptes : associe / collab1 / collab2 / collab3 (mot de passe : demo-cabinet-2026).
À ne jamais lancer sur la base de production.
"""

import random
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from pilotage import fabrique
from pilotage.echeances import generer_echeances
from pilotage.imports import importer_facturation, importer_temps
from pilotage.models import Collaborateur, CoutCollaborateur, Dossier, Echeance, Structure

MOT_DE_PASSE = "demo-cabinet-2026"

NOMS = [
    "Boulangerie du Parc", "Garage Martin", "SCI Les Tilleuls", "Transports Rhône Express", "Pharmacie Centrale",
    "Atelier Bois & Design", "Restaurant Le Comptoir", "Plomberie Durand", "Cabinet Kiné Bellevue", "SCI Horizon",
    "Fleurs & Jardins", "Informatique Services 07", "Coiffure Élégance", "Maçonnerie Fabre", "Taxi Ardèche",
    "Librairie des Arts", "Agence Immo Sud", "Électricité Roux", "Ferme du Plateau", "Studio Photo Lumière",
    "Boucherie Charcuterie Blanc", "Auto-École Conduite+", "SCI Les Vignes", "Traiteur Saveurs", "Menuiserie Alpine",
    "Optique Vision", "Brasserie de la Gare", "Paysagiste Vert", "Consulting Delta", "SCI du Moulin",
]
FORMES = ["SARL", "SAS", "EURL", "SASU", "EI", "SCI"]
TACHES_COMPTA = [("01", "SAISIE"), ("10", "REVISION"), ("07", "GESTION DOSSIER CLIENT"), ("11", "TELEPHONE")]


class Command(BaseCommand):
    help = "Charge des données de démonstration fictives (jamais en production)."

    def handle(self, *args, **opts):
        if not settings.DEBUG:
            raise CommandError("Refusé : DJANGO_DEBUG n'est pas activé (base de production ?).")
        rnd = random.Random(42)
        User = get_user_model()
        annee = date.today().year

        structures = [
            Structure.objects.get_or_create(numero_dossier_quadra=n, defaults={"nom": nom})[0]
            for n, nom in [("900001", "Structure A"), ("900002", "Structure B"), ("900003", "Structure C")]
        ]

        def compte(username, prenom, nom, initiales, role, cout):
            u, _ = User.objects.get_or_create(username=username, defaults={"first_name": prenom, "last_name": nom})
            u.set_password(MOT_DE_PASSE)
            u.is_staff = role == Collaborateur.ASSOCIE
            u.save()
            c, _ = Collaborateur.objects.update_or_create(
                initiales=initiales, defaults=dict(user=u, prenom=prenom, nom=nom, role=role)
            )
            if cout:
                CoutCollaborateur.objects.update_or_create(
                    collaborateur=c, annee=annee, defaults={"cout_employeur_annuel": Decimal(cout)}
                )
            return c

        associe = compte("associe", "Alex", "Associé", "AA", Collaborateur.ASSOCIE, None)
        collabs = [
            compte("collab1", "Camille", "Durand", "CDU", Collaborateur.COLLABORATEUR, 52000),
            compte("collab2", "Sacha", "Morel", "SMO", Collaborateur.COLLABORATEUR, 46000),
            compte("collab3", "Lou", "Bernard", "LBE", Collaborateur.COLLABORATEUR, 41000),
        ]

        interne, _ = Dossier.objects.get_or_create(
            code="900001", defaults={"nom": "Structure A (dossier interne)", "interne": True, "soumis_cfe": False}
        )
        dossiers = []
        noms = NOMS + [f"{n} (Privas)" for n in NOMS]
        for i, nom in enumerate(noms):
            forme = FORMES[i % len(FORMES)]
            d, _ = Dossier.objects.update_or_create(
                code=f"{910000 + i * 7:06d}",
                defaults=dict(
                    identifiant=nom.upper().replace(" ", "")[:10], nom=nom, responsable=collabs[i % 3],
                    forme_juridique=forme,
                    imposition=Dossier.IR if forme in ("EI", "SCI") else Dossier.IS,
                    regime_tva=Dossier.TVA_AUCUNE if forme == "SCI" else rnd.choice(
                        [Dossier.TVA_RN_MENSUEL, Dossier.TVA_RSI, Dossier.TVA_RSI, Dossier.TVA_RN_TRIMESTRIEL]
                    ),
                    cloture_mois=12 if i % 4 else rnd.choice([3, 6, 9]),
                    cloture_jour=31 if i % 4 else 30,
                    soumis_cfe=forme != "SCI",
                    jour_echeance_tva=rnd.choice([15, 16, 19, 21, 24]),
                ),
            )
            d.forfait = rnd.choice([2400, 3600, 4800, 6000, 8400, 12000, 15000])
            # Prix horaire visé entre 65 et 150 € : quelques dossiers deviennent déficitaires.
            d.heures_mois = d.forfait / rnd.choice([90, 120, 140, 155, 175, 210]) / 12
            dossiers.append(d)

        fin_mois = date.today().replace(day=1) - timedelta(days=1)
        for m in range(1, fin_mois.month + 1):
            debut = date(annee, m, 1)
            fin = (date(annee, m + 1, 1) - timedelta(days=1)) if m < 12 else date(annee, 12, 31)
            for k, c in enumerate(collabs):
                lignes = [(interne.code, "INTERNE", interne.nom, [
                    ("08", "GESTION INTERNE (Absences, Congés ...)", rnd.choice([35, 52.5, 70]) if m in (5, 8, 12) else rnd.choice([7, 14, 21])),
                    ("02", "SECRETARIAT", rnd.choice([4, 6, 8])),
                    ("R12", "FORMATION", rnd.choice([0, 0, 3.5, 7])),
                ])]
                for d in dossiers:
                    if d.responsable_id != c.id and rnd.random() > 0.08:
                        continue
                    h = max(0.25, round(d.heures_mois * rnd.uniform(0.3, 1.8) * 4) / 4)
                    taches = [(ct, lib, round(h * part * 4) / 4) for (ct, lib), part in zip(TACHES_COMPTA, (0.6, 0.2, 0.12, 0.08))]
                    taches = [t for t in taches if t[2] > 0]
                    if d.forme_juridique in ("SARL", "SAS") and m in (5, 6):
                        taches.append(("05", "JURIDIQUE", 1.5))
                    if taches:
                        lignes.append((d.code, d.identifiant, d.nom, taches))
                f = fabrique.journal_temps(c.initiales, f"{c.prenom} {c.nom.upper()}", debut, fin, lignes)
                importer_temps(f, f"temps_{c.initiales}_{m:02d}.xlsx", associe.user)

            for s_idx, s in enumerate(structures):
                factures = []
                for j, d in enumerate(dossiers):
                    if j % 3 != s_idx:
                        continue
                    articles = []
                    if m in (3, 6, 9, 12):
                        articles.append(("HONOTRIM", "Honoraires trimestre", "70600000", round(d.forfait * 0.22), 0))
                        articles.append(("FISCALES", "Télédéclarations fiscales", "70630000", 52, 0))
                        if d.forme_juridique in ("SARL", "SAS", "EURL", "SASU"):
                            articles.append(("HONOSOCTRIM", "Honoraires social trimestre", "70601900", 180, 0))
                    if m == 5:
                        articles.append(("FORCOA", "Bilan exercice clos", "70600000", round(d.forfait * 0.12), 0))
                        if d.forme_juridique in ("SARL", "SAS"):
                            articles.append(("AGO", "Approbation des comptes", "70650000", 350, 0))
                    if articles:
                        if rnd.random() < 0.15:
                            articles.append(("DEBOURSTTC", "Débours", "46710000", 0, round(rnd.uniform(20, 90), 2)))
                        factures.append((d.code, d.identifiant, d.nom, f"{m:02d}{j:04d}", date(annee, m, 28), articles))
                if factures:
                    f = fabrique.journal_ventes(s.numero_dossier_quadra, s.nom, annee, m, factures)
                    importer_facturation(f, f"ventes_{s.numero_dossier_quadra}_{m:02d}.xlsx", associe.user)

        n = generer_echeances(annee)
        hier = date.today() - timedelta(days=1)
        for e in Echeance.objects.filter(date_limite__lte=hier):
            if rnd.random() < 0.95:
                e.statut, e.fait_le, e.fait_par = Echeance.FAIT, e.date_limite - timedelta(days=rnd.randint(0, 6)), e.dossier.responsable
                e.save()
        self.stdout.write(self.style.SUCCESS(
            f"Données de démonstration chargées : {len(dossiers)} dossiers, {n} échéances. "
            f"Comptes associe / collab1 / collab2 / collab3, mot de passe « {MOT_DE_PASSE} »."
        ))
