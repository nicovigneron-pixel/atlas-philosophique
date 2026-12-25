"""Lecture des exports Excel de Cegid Quadra.

Deux états sont pris en charge, tels qu'exportés depuis Quadra :
- « Journal des Temps résumé » (Quadra BUREAU), un fichier par collaborateur ;
- « Journal des ventes en euros » (Quadra Gestion Interne), un fichier par structure.

Ce sont des états mis en page (lignes client, lignes de détail, sous-totaux) et
non des tableaux plats. Le lecteur repère la ligne d'en-tête par le nom de ses
colonnes, puis reconnaît chaque ligne d'après les cellules remplies. Le total
de l'export est toujours comparé à la somme des lignes lues : un écart bloque
l'import (signe que la mise en page a changé).

Ce module ne touche pas à la base de données.
"""

import calendar
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import openpyxl


class ErreurExport(ValueError):
    """L'export ne correspond pas au format attendu."""


def _texte(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def _nombre(v):
    """Convertit une cellule en Decimal (0 si vide). Accepte « 1 234,50 »."""
    if v is None or v == "":
        return Decimal("0")
    if isinstance(v, (int, float)):
        return Decimal(str(round(v, 2)))
    s = str(v).replace("\u00a0", "").replace(" ", "").replace(",", ".")
    try:
        return Decimal(s)
    except InvalidOperation as e:
        raise ErreurExport(f"Valeur numérique illisible : « {v} »") from e


def _date_fr(s):
    return datetime.strptime(s, "%d/%m/%Y").date()


def _lignes(fichier):
    try:
        wb = openpyxl.load_workbook(fichier, data_only=True, read_only=True)
    except Exception as e:  # fichier corrompu, mauvais format…
        raise ErreurExport("Le fichier n'est pas un classeur Excel (.xlsx) lisible.") from e
    ws = wb.worksheets[0]
    lignes = [tuple(r) for r in ws.iter_rows(values_only=True)]
    wb.close()
    return lignes


def _trouver_entete(lignes, colonnes_attendues):
    """Renvoie (index de ligne, {nom de colonne: index}) de la ligne d'en-tête."""
    for i, r in enumerate(lignes):
        noms = [_texte(c) for c in r]
        if all(c in noms for c in colonnes_attendues):
            return i, {n: j for j, n in enumerate(noms) if n}
    raise ErreurExport(
        "Ligne d'en-tête introuvable (colonnes attendues : " + ", ".join(colonnes_attendues) + ")."
    )


def _cellule(r, idx):
    return r[idx] if idx < len(r) else None


# --------------------------------------------------------------------------- temps


@dataclass
class LigneTempsLue:
    code_dossier: str
    identifiant_dossier: str
    nom_dossier: str
    code_tache: str
    libelle_tache: str
    heures: Decimal


@dataclass
class JournalTemps:
    initiales: str
    nom_collaborateur: str
    date_debut: date
    date_fin: date
    total: Decimal
    lignes: list = field(default_factory=list)

    @property
    def somme_lignes(self):
        return sum((l.heures for l in self.lignes), Decimal("0"))


RE_PERIODE_TEMPS = re.compile(r"Journal des Temps.*?du\s+(\d{2}/\d{2}/\d{4})\s+au\s+(\d{2}/\d{2}/\d{4})", re.I)
RE_COLLABORATEUR = re.compile(r"^Collaborateur\s*:\s*(\S+)\s+(.+)$", re.I)


def lire_journal_temps(fichier):
    lignes = _lignes(fichier)

    periode = None
    for r in lignes[:10]:
        for c in r:
            m = RE_PERIODE_TEMPS.search(_texte(c))
            if m:
                periode = (_date_fr(m.group(1)), _date_fr(m.group(2)))
                break
        if periode:
            break
    if not periode:
        raise ErreurExport("Période introuvable : ce fichier n'est pas un « Journal des Temps » Quadra.")

    i_entete, col = _trouver_entete(lignes, ["Code", "Identifiant", "Nom client / Tâche", "Heures"])
    c_code, c_ident, c_nom, c_heures = col["Code"], col["Identifiant"], col["Nom client / Tâche"], col["Heures"]

    collaborateurs = []
    total = None
    dossier = None
    resultat_lignes = []
    for r in lignes[i_entete + 1:]:
        code = _texte(_cellule(r, c_code))
        ident = _texte(_cellule(r, c_ident))
        nom = _texte(_cellule(r, c_nom))
        heures = _cellule(r, c_heures)

        m = RE_COLLABORATEUR.match(nom) if not code and not ident else None
        if m:
            collaborateurs.append((m.group(1), m.group(2).strip()))
            continue
        if not code and not ident and nom == "Total":
            total = _nombre(heures)
            continue
        if code:
            dossier = (code, ident, nom)
            continue
        if ident and heures not in (None, ""):
            if dossier is None:
                raise ErreurExport(f"Tâche « {ident} {nom} » trouvée avant toute ligne client.")
            resultat_lignes.append(
                LigneTempsLue(dossier[0], dossier[1], dossier[2], ident, nom, _nombre(heures))
            )
        # Les lignes « Total Client … » et vides sont ignorées.

    if len(collaborateurs) != 1:
        raise ErreurExport(
            "L'export doit concerner un seul collaborateur "
            f"({len(collaborateurs)} trouvé(s))."
        )
    if total is None:
        raise ErreurExport("Ligne « Total » introuvable en fin d'export.")

    journal = JournalTemps(
        initiales=collaborateurs[0][0],
        nom_collaborateur=collaborateurs[0][1],
        date_debut=periode[0],
        date_fin=periode[1],
        total=total,
        lignes=resultat_lignes,
    )
    if journal.somme_lignes != total:
        raise ErreurExport(
            f"Contrôle des totaux en échec : {journal.somme_lignes} h lues pour un total de {total} h "
            "dans l'export. La mise en page a peut-être changé."
        )
    return journal


# ----------------------------------------------------------------------- facturation


@dataclass
class LigneFactureLue:
    code_dossier: str
    identifiant_dossier: str
    nom_dossier: str
    numero_facture: str
    date: date
    article: str
    libelle: str
    compte: str
    montant_ht: Decimal
    montant_autres: Decimal


@dataclass
class JournalVentes:
    numero_structure: str
    nom_structure: str
    date_debut: date
    date_fin: date
    total_honoraires: Decimal
    total_autres: Decimal
    lignes: list = field(default_factory=list)

    @property
    def somme_honoraires(self):
        return sum((l.montant_ht for l in self.lignes), Decimal("0"))

    @property
    def somme_autres(self):
        return sum((l.montant_autres for l in self.lignes), Decimal("0"))


RE_ENTETE_STRUCTURE = re.compile(r"^(\d+)\s*-\s*(.+?)\s*-\s*Dossier en Euros", re.I)
RE_PERIODE_VENTES = re.compile(
    r"JOURNAL DES VENTES.*?P[ée]riode\s+(\d{2})/(\d{4})(?:\s*(?:à|au|-)\s*(\d{2})/(\d{4}))?", re.I
)


def lire_journal_ventes(fichier):
    lignes = _lignes(fichier)

    structure = None
    periode = None
    for r in lignes[:10]:
        for c in r:
            t = _texte(c)
            m = RE_ENTETE_STRUCTURE.match(t)
            if m and not structure:
                structure = (m.group(1), m.group(2))
            m = RE_PERIODE_VENTES.search(t)
            if m and not periode:
                m1, a1 = int(m.group(1)), int(m.group(2))
                m2, a2 = (int(m.group(3)), int(m.group(4))) if m.group(3) else (m1, a1)
                periode = (date(a1, m1, 1), date(a2, m2, calendar.monthrange(a2, m2)[1]))
    if not periode:
        raise ErreurExport("Période introuvable : ce fichier n'est pas un « Journal des ventes » Quadra.")
    if not structure:
        raise ErreurExport("Structure introuvable dans l'en-tête de l'export.")

    i_entete, col = _trouver_entete(
        lignes, ["Code", "Identifiant", "Client", "Compte", "Facture", "Date", "HT Honor.", "HT Autres"]
    )
    c = {k: col[k] for k in ["Code", "Identifiant", "Client", "Compte", "Facture", "Date", "HT Honor.", "HT Autres"]}

    facture = None
    total_h = total_a = None
    resultat = []
    controles_factures = []  # (n° facture, HT attendu, HT autres attendu)
    for r in lignes[i_entete + 1:]:
        code = _texte(_cellule(r, c["Code"]))
        ident = _texte(_cellule(r, c["Identifiant"]))
        client = _texte(_cellule(r, c["Client"]))
        if not code and client == "Total général":
            total_h = _nombre(_cellule(r, c["HT Honor."]))
            total_a = _nombre(_cellule(r, c["HT Autres"]))
            break
        if code:
            num = _texte(_cellule(r, c["Facture"]))
            d = _cellule(r, c["Date"])
            d = d.date() if isinstance(d, datetime) else _date_fr(_texte(d))
            facture = (code, ident, client, num, d)
            controles_factures.append(
                (num, _nombre(_cellule(r, c["HT Honor."])), _nombre(_cellule(r, c["HT Autres"])))
            )
            continue
        if ident and facture:
            resultat.append(
                LigneFactureLue(
                    code_dossier=facture[0],
                    identifiant_dossier=facture[1],
                    nom_dossier=facture[2],
                    numero_facture=facture[3],
                    date=facture[4],
                    article=ident,
                    libelle=client,
                    compte=_texte(_cellule(r, c["Compte"])),
                    montant_ht=_nombre(_cellule(r, c["HT Honor."])),
                    montant_autres=_nombre(_cellule(r, c["HT Autres"])),
                )
            )
        # Lignes de filtre (« Clients + Sortis… ») et vides ignorées.

    if total_h is None:
        raise ErreurExport("Ligne « Total général » introuvable.")

    journal = JournalVentes(
        numero_structure=structure[0],
        nom_structure=structure[1],
        date_debut=periode[0],
        date_fin=periode[1],
        total_honoraires=total_h,
        total_autres=total_a,
        lignes=resultat,
    )
    for num, ht, autres in controles_factures:
        lues = [l for l in resultat if l.numero_facture == num]
        if sum((l.montant_ht for l in lues), Decimal(0)) != ht or sum(
            (l.montant_autres for l in lues), Decimal(0)
        ) != autres:
            raise ErreurExport(f"Facture {num} : le détail des lignes ne correspond pas au total de la facture.")
    if journal.somme_honoraires != total_h or journal.somme_autres != total_a:
        raise ErreurExport(
            f"Contrôle des totaux en échec : {journal.somme_honoraires} € d'honoraires lus pour "
            f"{total_h} € dans l'export."
        )
    return journal
