"""Calcul de la rentabilité (jamais stockée, toujours recalculée).

Méthode retenue (à valider par le cabinet) :

- Honoraires = HT honoraires des factures datées dans la période, hors comptes
  « exclus du CA » (débours). Les avoirs viennent en déduction.
- Heures productives = heures pointées sur un dossier client (non interne) et
  sur un code tâche dont la mission n'est pas interne.
- Coût horaire d'un collaborateur =
      coût employeur annuel × (mois couverts par ses imports / 12)
      ÷ ses heures productives sur ces mois.
  Tout le coût salarial est ainsi réparti sur les heures facturables : les
  absences, congés et temps internes sont absorbés par les dossiers.
- Marge = honoraires − Σ (heures × coût horaire du collaborateur).
  C'est une MARGE SUR COÛT SALARIAL DIRECT : les frais de structure (loyer,
  logiciels, temps des associés non salariés…) ne sont pas déduits.

La période est l'année civile : la facturation étant trimestrielle ou annuelle,
un calcul mensuel serait trompeur.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from .models import Collaborateur, CoutCollaborateur, ImportTemps, LigneFacture, LigneTemps

ZERO = Decimal("0")
NON_AFFECTE = "Non affecté"


def _arrondi(x, n="0.01"):
    return x.quantize(Decimal(n)) if x is not None else None


@dataclass
class Agregat:
    honoraires: Decimal = ZERO
    heures: Decimal = ZERO
    cout: Decimal = ZERO
    cout_incomplet: bool = False  # au moins un collaborateur sans coût renseigné

    @property
    def marge(self):
        return None if self.cout_incomplet else self.honoraires - self.cout

    @property
    def taux_marge(self):
        m = self.marge
        return None if m is None or not self.honoraires else _arrondi(m / self.honoraires * 100, "0.1")

    @property
    def prix_horaire(self):
        """Honoraires ÷ heures : prix de vente horaire apparent."""
        return _arrondi(self.honoraires / self.heures) if self.heures else None

    def ajouter_heures(self, heures, taux):
        self.heures += heures
        if taux is None:
            self.cout_incomplet = True
        else:
            self.cout += heures * taux


@dataclass
class ProfilCollaborateur:
    collaborateur: Collaborateur
    heures_totales: Decimal = ZERO
    heures_productives: Decimal = ZERO
    mois_couverts: set = field(default_factory=set)
    cout_annuel: Decimal | None = None

    @property
    def heures_internes(self):
        return self.heures_totales - self.heures_productives

    @property
    def taux_productivite(self):
        if not self.heures_totales:
            return None
        return _arrondi(self.heures_productives / self.heures_totales * 100, "0.1")

    @property
    def cout_periode(self):
        if self.cout_annuel is None or not self.mois_couverts:
            return None
        return self.cout_annuel * len(self.mois_couverts) / 12

    @property
    def cout_horaire(self):
        c = self.cout_periode
        if c is None or not self.heures_productives:
            return None
        return c / self.heures_productives


def _mois(debut, fin):
    m = set()
    a, mo = debut.year, debut.month
    while (a, mo) <= (fin.year, fin.month):
        m.add(mo)
        a, mo = (a + 1, 1) if mo == 12 else (a, mo + 1)
    return m


def _est_productive(ligne):
    mission = ligne.code_tache.mission
    return not ligne.dossier.interne and not (mission and mission.interne)


class Rentabilite:
    """Tous les agrégats d'une année, calculés en une passe."""

    def __init__(self, annee):
        self.annee = annee
        debut, fin = date(annee, 1, 1), date(annee, 12, 31)

        self.temps = list(
            LigneTemps.objects.filter(import_temps__date_debut__year=annee).select_related(
                "dossier", "dossier__responsable", "code_tache__mission", "import_temps__collaborateur"
            )
        )
        self.factures = list(
            LigneFacture.objects.filter(date__range=(debut, fin), compte__exclu_du_ca=False).select_related(
                "dossier", "dossier__responsable", "compte__mission"
            )
        )

        couts = {c.collaborateur_id: c.cout_employeur_annuel for c in CoutCollaborateur.objects.filter(annee=annee)}
        self.profils = {}
        for c in Collaborateur.objects.all():
            self.profils[c.id] = ProfilCollaborateur(c, cout_annuel=couts.get(c.id))
        for l in self.temps:
            p = self.profils[l.import_temps.collaborateur_id]
            p.heures_totales += l.heures
            if _est_productive(l):
                p.heures_productives += l.heures
        for imp in ImportTemps.objects.filter(date_debut__year=annee):
            self.profils[imp.collaborateur_id].mois_couverts |= _mois(imp.date_debut, imp.date_fin)

        self.taux = {cid: p.cout_horaire for cid, p in self.profils.items()}

        self.cabinet = Agregat()
        self.par_dossier = defaultdict(Agregat)
        self.par_mission = defaultdict(Agregat)
        # (dossier_id, collaborateur_id) -> heures, pour la contribution de chacun
        self.heures_dossier_collab = defaultdict(lambda: ZERO)
        self.heures_dossier_mission = defaultdict(lambda: ZERO)
        self.dossiers = {}

        for f in self.factures:
            self.dossiers[f.dossier_id] = f.dossier
            mission = f.compte.mission.libelle if f.compte.mission else NON_AFFECTE
            for agg in (self.cabinet, self.par_dossier[f.dossier_id], self.par_mission[mission]):
                agg.honoraires += f.montant_ht

        for l in self.temps:
            if not _est_productive(l):
                continue
            self.dossiers[l.dossier_id] = l.dossier
            cid = l.import_temps.collaborateur_id
            taux = self.taux[cid]
            mission = l.code_tache.mission.libelle if l.code_tache.mission else NON_AFFECTE
            for agg in (self.cabinet, self.par_dossier[l.dossier_id], self.par_mission[mission]):
                agg.ajouter_heures(l.heures, taux)
            self.heures_dossier_collab[(l.dossier_id, cid)] += l.heures
            self.heures_dossier_mission[(l.dossier_id, mission)] += l.heures

    # ------------------------------------------------------------------ vues

    def portefeuille(self, collaborateur):
        """Agrégat des dossiers dont le collaborateur est responsable."""
        total = Agregat()
        lignes = []
        for did, d in self.dossiers.items():
            if d.responsable_id != collaborateur.id:
                continue
            a = self.par_dossier[did]
            total.honoraires += a.honoraires
            total.heures += a.heures
            total.cout += a.cout
            total.cout_incomplet |= a.cout_incomplet
            lignes.append((d, a, self.heures_dossier_collab.get((did, collaborateur.id), ZERO)))
        lignes.sort(key=lambda x: x[1].honoraires, reverse=True)
        return total, lignes

    def lignes_dossiers(self, dossiers_autorises=None):
        res = [
            (d, self.par_dossier[did])
            for did, d in self.dossiers.items()
            if not d.interne and (dossiers_autorises is None or did in dossiers_autorises)
        ]
        res.sort(key=lambda x: x[1].honoraires, reverse=True)
        return res

    def missions(self):
        return sorted(self.par_mission.items(), key=lambda x: (x[0] == NON_AFFECTE, -x[1].honoraires))

    def detail_dossier(self, dossier):
        """Heures par mission et par collaborateur, factures du dossier."""
        par_mission = {m: h for (did, m), h in self.heures_dossier_mission.items() if did == dossier.id}
        par_collab = [
            (self.profils[cid].collaborateur, h, self.taux[cid])
            for (did, cid), h in self.heures_dossier_collab.items()
            if did == dossier.id
        ]
        par_collab.sort(key=lambda x: -x[1])
        factures = [f for f in self.factures if f.dossier_id == dossier.id]
        return self.par_dossier.get(dossier.id, Agregat()), par_mission, par_collab, factures
