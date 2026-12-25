"""Fabrique de faux exports Quadra, reproduisant la mise en page réelle.

Sert aux tests et aux données de démonstration : aucune donnée réelle de
client ne doit figurer dans le dépôt de code.
"""

import io
from datetime import date

from openpyxl import Workbook


def _classeur(lignes):
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    for r in lignes:
        ws.append(list(r))
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def journal_temps(initiales, nom, debut, fin, dossiers, total=None):
    """dossiers : [(code, identifiant, nom, [(code_tache, libellé, heures), ...]), ...]"""
    vide = (None,) + ("",) * 9
    lignes = [
        (None, f"Cegid Quadra BUREAU - CABINET DEMO - Collaborateur : 9999 Admin Demo - Présent et disponible",
         None, None, None, None, None, None, None, f"Edité le {date.today():%d/%m/%Y} à 10h00"),
        (None,) * 10,
        (None, f"Journal des Temps résumé du {debut:%d/%m/%Y} au {fin:%d/%m/%Y}") + (None,) * 8,
        (None, "Tous - ") + (None,) * 8,
        (None,) * 10,
        (None, "Code", "Identifiant", "Nom client / Tâche", "Heures", "", "Km", "H. opérat.", "H. non op.", "% H. Opér."),
        (None, "", "", f"Collaborateur : {initiales} {nom}", "", "", "", "", "", ""),
    ]
    somme = sum(h for _, _, _, taches in dossiers for _, _, h in taches)
    for code, ident, nom_d, taches in dossiers:
        lignes.append((None, code, ident, nom_d, "", "", "", "", "", ""))
        sous_total = 0
        for ct, lib, h in taches:
            pct = round(h / somme * 100, 2) if somme else 0
            lignes.append((None, "", ct, lib, h, "", "", h, "", pct))
            sous_total += h
        if len(taches) > 1:
            lignes.append((None, "", "", f"Total Client {nom_d}", sous_total, "", "", sous_total, "", ""))
    lignes.append((None, "", "", "Total", somme if total is None else total, "", "", somme, "", 100))
    lignes.append(vide)
    return _classeur(lignes)


def journal_ventes(numero, nom_structure, annee, mois, factures, total=None):
    """factures : [(code, identifiant, client, n° facture, date, [(article, libellé, compte, ht, autres)]), ...]"""
    vide = (None,) + ("",) * 12
    lignes = [
        (None, f"{numero} - {nom_structure} - Dossier en Euros - Cegid Quadra Gestion Interne") + (None,) * 10
        + (f"Edité le {date.today():%d/%m/%Y} à 10h00",),
        (None,) * 13,
        (None, f"JOURNAL DES VENTES EN EUROS - Période {mois:02d}/{annee}") + (None,) * 11,
        (None,) * 13,
        (None, "Code", "Identifiant", "Client", "Compte", "Facture", "Date", "HT Honor.", "HT Autres", "TVA", "TTC", "R.", "E."),
        (None, "", "", "Clients + Sortis classés par : Code", "", "", "", "", "", "", "", "", ""),
        (None, "", "", "Dossiers Clients + Sortis : tous", "", "", "", "", "", "", "", "", ""),
    ]
    tot_h = tot_a = 0
    for code, ident, client, num, d, articles in factures:
        ht = round(sum(a[3] for a in articles), 2)
        autres = round(sum(a[4] for a in articles), 2)
        tva = round(ht * 0.2, 2)
        lignes.append((None, code, ident, client, "01" + code, num, f"{d:%d/%m/%Y}", ht, autres or "", tva,
                       round(ht + autres + tva, 2), "", "C"))
        for art, lib, compte, h, a in articles:
            lignes.append((None, "", art, lib, compte, "", "", h if h else "", a if a else "", "", "", "", "C"))
        tot_h += ht
        tot_a += autres
    tot_h = round(tot_h, 2) if total is None else total
    lignes.append((None, "", "", "Total général", "", "", "", tot_h, round(tot_a, 2), round(tot_h * 0.2, 2),
                   round(tot_h * 1.2 + tot_a, 2), "E", ""))
    lignes.append(vide)
    lignes.append((None, "Détail", "TVA") + ("",) * 10)
    return _classeur(lignes)
