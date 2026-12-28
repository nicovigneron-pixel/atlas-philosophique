"""Enregistrement en base des exports Quadra lus par quadra.py.

Règles :
- Redéposer exactement la même période remplace l'import précédent (correction).
- Une période qui chevauche partiellement un import existant est refusée, pour
  ne jamais compter deux fois les mêmes heures ou factures.
- Un dossier, un code tâche ou un compte inconnu est créé automatiquement et
  signalé « à compléter » (responsable, mission) dans le tableau de bord.
"""

from dataclasses import dataclass, field

from django.db import transaction
from openpyxl import load_workbook

from .models import (
    CodeTache,
    Collaborateur,
    CompteVente,
    Dossier,
    ImportFacturation,
    ImportTemps,
    LigneFacture,
    LigneTemps,
    Structure,
)
from .quadra import ErreurExport, lire_journal_temps, lire_journal_ventes


@dataclass
class CompteRendu:
    objet: object
    remplace: bool = False
    nouveaux_dossiers: list = field(default_factory=list)
    nouveaux_codes: list = field(default_factory=list)


def _dossier(code, identifiant, nom, crees):
    d, cree = Dossier.objects.get_or_create(code=code, defaults={"identifiant": identifiant, "nom": nom or code})
    if cree:
        crees.append(d)
    return d


def _verifier_chevauchement(qs, debut, fin):
    """Renvoie l'import de même période à remplacer, ou lève si chevauchement partiel."""
    identique = None
    for imp in qs.filter(date_debut__lte=fin, date_fin__gte=debut):
        if imp.date_debut == debut and imp.date_fin == fin:
            identique = imp
        else:
            raise ErreurExport(
                f"La période {debut:%d/%m/%Y}–{fin:%d/%m/%Y} chevauche un import déjà déposé "
                f"({imp.date_debut:%d/%m/%Y}–{imp.date_fin:%d/%m/%Y}). "
                "Supprimez-le d'abord ou exportez une période qui ne se recoupe pas."
            )
    return identique


@transaction.atomic
def importer_temps(fichier, nom_fichier, utilisateur):
    journal = lire_journal_temps(fichier)
    if journal.date_debut.year != journal.date_fin.year:
        raise ErreurExport("Un import de temps doit rester dans une même année civile.")

    try:
        collab = Collaborateur.objects.get(initiales__iexact=journal.initiales)
    except Collaborateur.DoesNotExist:
        raise ErreurExport(
            f"Collaborateur « {journal.initiales} {journal.nom_collaborateur} » inconnu : "
            "créez-le d'abord avec ces initiales Quadra."
        ) from None

    profil = getattr(utilisateur, "collaborateur", None)
    if not (profil and (profil.est_associe or profil == collab)):
        raise ErreurExport(
            f"Ce journal concerne {collab} : vous ne pouvez déposer que vos propres temps."
        )

    ancien = _verifier_chevauchement(collab.imports_temps.all(), journal.date_debut, journal.date_fin)
    if ancien:
        ancien.delete()

    imp = ImportTemps.objects.create(
        collaborateur=collab,
        date_debut=journal.date_debut,
        date_fin=journal.date_fin,
        total_controle=journal.total,
        nom_fichier=nom_fichier[:255],
        importe_par=utilisateur,
    )
    cr = CompteRendu(objet=imp, remplace=bool(ancien))
    codes = {}
    lignes = []
    for l in journal.lignes:
        if l.code_tache not in codes:
            ct, cree = CodeTache.objects.get_or_create(code=l.code_tache, defaults={"libelle": l.libelle_tache})
            if cree:
                cr.nouveaux_codes.append(ct)
            codes[l.code_tache] = ct
        d = _dossier(l.code_dossier, l.identifiant_dossier, l.nom_dossier, cr.nouveaux_dossiers)
        lignes.append(LigneTemps(import_temps=imp, dossier=d, code_tache=codes[l.code_tache], heures=l.heures))
    LigneTemps.objects.bulk_create(lignes)
    return cr


@transaction.atomic
def importer_facturation(fichier, nom_fichier, utilisateur):
    journal = lire_journal_ventes(fichier)
    try:
        structure = Structure.objects.get(numero_dossier_quadra=journal.numero_structure)
    except Structure.DoesNotExist:
        raise ErreurExport(
            f"Structure n° {journal.numero_structure} ({journal.nom_structure}) inconnue : "
            "déclarez-la d'abord dans l'administration."
        ) from None

    ancien = _verifier_chevauchement(structure.imports.all(), journal.date_debut, journal.date_fin)
    if ancien:
        ancien.delete()

    imp = ImportFacturation.objects.create(
        structure=structure,
        date_debut=journal.date_debut,
        date_fin=journal.date_fin,
        total_honoraires_controle=journal.total_honoraires,
        total_autres_controle=journal.total_autres,
        nom_fichier=nom_fichier[:255],
        importe_par=utilisateur,
    )
    cr = CompteRendu(objet=imp, remplace=bool(ancien))
    comptes = {}
    lignes = []
    for l in journal.lignes:
        if l.compte not in comptes:
            cv, cree = CompteVente.objects.get_or_create(
                compte=l.compte,
                defaults={"libelle": l.libelle, "exclu_du_ca": l.compte.startswith("467")},
            )
            if cree:
                cr.nouveaux_codes.append(cv)
            comptes[l.compte] = cv
        d = _dossier(l.code_dossier, l.identifiant_dossier, l.nom_dossier, cr.nouveaux_dossiers)
        lignes.append(
            LigneFacture(
                import_facturation=imp,
                dossier=d,
                numero_facture=l.numero_facture,
                date=l.date,
                article=l.article,
                libelle=l.libelle,
                compte=comptes[l.compte],
                montant_ht=l.montant_ht,
                montant_autres=l.montant_autres,
            )
        )
    LigneFacture.objects.bulk_create(lignes)
    return cr


# ------------------------------------------------------------------- liste des dossiers

COLONNES_DOSSIERS = [
    "Code", "Nom", "Responsable (initiales)", "Forme juridique", "Régime TVA",
    "Imposition (IS/IR)", "Clôture (JJ/MM)", "CFE (O/N)", "Jour échéance TVA", "Interne (O/N)",
]
REGIMES_TVA_SAISIE = {
    "": "", "aucune": Dossier.TVA_AUCUNE, "franchise": Dossier.TVA_AUCUNE, "non redevable": Dossier.TVA_AUCUNE,
    "rn mensuel": Dossier.TVA_RN_MENSUEL, "mensuel": Dossier.TVA_RN_MENSUEL,
    "rn trimestriel": Dossier.TVA_RN_TRIMESTRIEL, "trimestriel": Dossier.TVA_RN_TRIMESTRIEL,
    "mini-réel": Dossier.TVA_RN_MENSUEL, "mini réel": Dossier.TVA_RN_MENSUEL,
    "rsi": Dossier.TVA_RSI, "ca12": Dossier.TVA_RSI, "simplifié": Dossier.TVA_RSI,
    "rsa": Dossier.TVA_RSA, "ca12a": Dossier.TVA_RSA, "ca12 agricole": Dossier.TVA_RSA, "agricole": Dossier.TVA_RSA,
}


def _txt(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


@transaction.atomic
def importer_dossiers(fichier):
    """Crée ou met à jour les dossiers depuis le modèle Excel (voir COLONNES_DOSSIERS).

    Seules les cellules remplies modifient le dossier : une colonne laissée vide
    ne remet pas à zéro une information déjà saisie.
    """
    try:
        ws = load_workbook(fichier, data_only=True, read_only=True).worksheets[0]
    except Exception as e:
        raise ErreurExport("Le fichier n'est pas un classeur Excel (.xlsx) lisible.") from e
    lignes = list(ws.iter_rows(values_only=True))
    if not lignes or [_txt(c) for c in lignes[0][: len(COLONNES_DOSSIERS)]] != COLONNES_DOSSIERS:
        raise ErreurExport("Utilisez le modèle téléchargeable : les colonnes ne correspondent pas.")

    collabs = {c.initiales.upper(): c for c in Collaborateur.objects.all()}
    crees = maj = 0
    erreurs = []
    for n, r in enumerate(lignes[1:], start=2):
        r = list(r) + [None] * len(COLONNES_DOSSIERS)
        code, nom, resp, forme, tva, impot, cloture, cfe, jour_tva, interne = (_txt(v) for v in r[: len(COLONNES_DOSSIERS)])
        if not code:
            continue
        if code.isdigit() and len(code) < 6:
            code = code.zfill(6)  # Excel supprime les zéros initiaux des codes Quadra
        d, cree = Dossier.objects.get_or_create(code=code, defaults={"nom": nom or code})
        if nom:
            d.nom = nom
        if resp:
            if resp.upper() not in collabs:
                erreurs.append(f"Ligne {n} : initiales « {resp} » inconnues.")
            else:
                d.responsable = collabs[resp.upper()]
        if forme:
            d.forme_juridique = forme.upper()
        if tva:
            cle = tva.lower()
            if cle not in REGIMES_TVA_SAISIE:
                erreurs.append(f"Ligne {n} : régime TVA « {tva} » non reconnu.")
            else:
                d.regime_tva = REGIMES_TVA_SAISIE[cle]
        if impot:
            if impot.lower() not in ("is", "ir"):
                erreurs.append(f"Ligne {n} : imposition « {impot} » (IS ou IR attendu).")
            else:
                d.imposition = impot.lower()
        if cloture:
            try:
                jj, mm = (int(x) for x in cloture.replace("-", "/").split("/")[:2])
                assert 1 <= jj <= 31 and 1 <= mm <= 12
                d.cloture_jour, d.cloture_mois = jj, mm
            except (ValueError, AssertionError):
                erreurs.append(f"Ligne {n} : clôture « {cloture} » (format JJ/MM attendu).")
        if cfe:
            d.soumis_cfe = cfe.upper().startswith("O")
        if jour_tva:
            try:
                d.jour_echeance_tva = max(1, min(31, int(float(jour_tva))))
            except ValueError:
                erreurs.append(f"Ligne {n} : jour d'échéance TVA « {jour_tva} » invalide.")
        if interne:
            d.interne = interne.upper().startswith("O")
        d.save()
        crees += cree
        maj += not cree
    return crees, maj, erreurs
