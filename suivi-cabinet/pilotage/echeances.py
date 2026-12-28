"""Génération des échéances fiscales et juridiques des dossiers.

ATTENTION : les règles ci-dessous sont des règles générales simplifiées, à
contrôler chaque année avec le calendrier fiscal officiel (impots.gouv.fr,
BOFiP) : les lois de finances et les délais supplémentaires accordés pour les
télédéclarations (souvent +15 jours pour la liasse) les modifient. Les dates
générées sont prudentes (jamais postérieures à la date légale de base) et
chaque échéance peut être corrigée ou marquée « non applicable » à la main.

Règles appliquées :
- TVA réel normal (CA3) : mois M (ou trimestre) déclaré en M+1 au jour fixé
  pour le dossier (CGI, ann. IV, art. 39 : entre le 15 et le 24).
- TVA réel simplifié (CA12) : exercice calendaire → 2e jour ouvré suivant le
  1er mai ; sinon dans les 3 mois de la clôture (CGI, art. 287, 3).
  Acomptes en juillet et décembre, au jour fixé pour le dossier.
- TVA simplifié agricole (CA12A, CGI art. 1693 bis) : déclaration annuelle à
  la même date que la CA12 (À VÉRIFIER) ; les acomptes ne sont pas générés
  (leur calendrier propre au régime agricole reste à paramétrer).
- IS : acomptes les 15 mars, 15 juin, 15 septembre et 15 décembre ; solde le 15
  du 4e mois suivant la clôture (15 mai pour une clôture au 31/12)
  (CGI, art. 1668). Les acomptes ne sont pas dus si l'IS de référence est
  inférieur à 3 000 € : à marquer « non applicable ».
- Déclaration de résultat : IS → 3 mois après la clôture, ou 2e jour ouvré
  suivant le 1er mai si clôture au 31/12 (CGI, art. 223) ; IR (BIC, BNC, SCI)
  → 2e jour ouvré suivant le 1er mai (CGI, art. 175).
- CFE : 15 décembre (CGI, art. 1679 quinquies).
- Sociétés commerciales (SARL, EURL, SAS, SASU, SA, SNC) : approbation des
  comptes dans les 6 mois de la clôture (C. com., art. L. 223-26, L. 225-100) ;
  dépôt au greffe dans le mois suivant (2 mois par voie électronique)
  (C. com., art. L. 232-21 s.) — calculé ici à partir de la date limite d'AG.

Les échéances fiscales tombant un samedi, un dimanche ou un jour férié sont
reportées au premier jour ouvré suivant.
"""

import calendar
from datetime import date, timedelta

from django.db import transaction

from .models import Dossier, Echeance, TypeObligation

SOCIETES_COMMERCIALES = {"SARL", "EURL", "SAS", "SASU", "SA", "SNC", "SELARL", "SELAS"}


# ----------------------------------------------------------------- jours ouvrés


def _paques(annee):
    """Dimanche de Pâques (algorithme de Meeus/Jones/Butcher)."""
    a, b, c = annee % 19, annee // 100, annee % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mois = (h + l - 7 * m + 114) // 31
    jour = (h + l - 7 * m + 114) % 31 + 1
    return date(annee, mois, jour)


def jours_feries(annee):
    p = _paques(annee)
    return {
        date(annee, 1, 1), date(annee, 5, 1), date(annee, 5, 8), date(annee, 7, 14),
        date(annee, 8, 15), date(annee, 11, 1), date(annee, 11, 11), date(annee, 12, 25),
        p + timedelta(days=1), p + timedelta(days=39), p + timedelta(days=50),
    }


def est_ouvre(d):
    return d.weekday() < 5 and d not in jours_feries(d.year)


def report_jour_ouvre(d):
    while not est_ouvre(d):
        d += timedelta(days=1)
    return d


def deuxieme_jour_ouvre_apres_1er_mai(annee):
    d, n = date(annee, 5, 1), 0
    while n < 2:
        d += timedelta(days=1)
        if est_ouvre(d):
            n += 1
    return d


def _jour(annee, mois, jour):
    """Date en bornant le jour à la fin du mois (31 → 30 ou 28/29)."""
    return date(annee, mois, min(jour, calendar.monthrange(annee, mois)[1]))


def _plus_mois(d, n, jour=None):
    m = d.month - 1 + n
    a, m = d.year + m // 12, m % 12 + 1
    return _jour(a, m, jour if jour is not None else d.day)


def date_cloture(dossier, annee):
    return _jour(annee, dossier.cloture_mois, dossier.cloture_jour)


# ----------------------------------------------------------------------- règles


def echeances_theoriques(dossier, annee):
    """Liste de (code type, période, date limite) dont la date tombe dans l'année."""
    res = []
    jt = dossier.jour_echeance_tva

    if dossier.regime_tva == Dossier.TVA_RN_MENSUEL:
        for m in range(1, 13):
            mois_decl = date(annee, m, 1)
            mois_concerne = _plus_mois(mois_decl, -1, 1)
            res.append(("TVA_CA3", f"TVA {mois_concerne:%m/%Y}", report_jour_ouvre(_jour(annee, m, jt))))
    elif dossier.regime_tva == Dossier.TVA_RN_TRIMESTRIEL:
        for t, m in ((4, 1), (1, 4), (2, 7), (3, 10)):
            a_t = annee - 1 if t == 4 else annee
            res.append(("TVA_CA3", f"TVA T{t} {a_t}", report_jour_ouvre(_jour(annee, m, jt))))
    elif dossier.regime_tva == Dossier.TVA_RSI:
        res.append(("TVA_ACOMPTE_RSI", f"Acompte TVA juillet {annee}", report_jour_ouvre(_jour(annee, 7, jt))))
        res.append(("TVA_ACOMPTE_RSI", f"Acompte TVA décembre {annee}", report_jour_ouvre(_jour(annee, 12, jt))))

    for a_clot in (annee - 1, annee):
        clot = date_cloture(dossier, a_clot)
        libelle_ex = f"Exercice clos le {clot:%d/%m/%Y}"
        cloture_31_12 = (dossier.cloture_mois, dossier.cloture_jour) == (12, 31)

        if dossier.regime_tva in (Dossier.TVA_RSI, Dossier.TVA_RSA):
            d = deuxieme_jour_ouvre_apres_1er_mai(a_clot + 1) if cloture_31_12 else report_jour_ouvre(_plus_mois(clot, 3))
            res.append(("TVA_CA12", libelle_ex, d))

        if dossier.imposition == Dossier.IS:
            d = deuxieme_jour_ouvre_apres_1er_mai(a_clot + 1) if cloture_31_12 else report_jour_ouvre(_plus_mois(clot, 3))
            res.append(("LIASSE", libelle_ex, d))
            # 15 du 4e mois suivant la clôture, mais 15 mai pour une clôture au 31/12.
            solde = date(a_clot + 1, 5, 15) if cloture_31_12 else _plus_mois(clot, 4, 15)
            res.append(("IS_SOLDE", libelle_ex, report_jour_ouvre(solde)))
        elif dossier.imposition == Dossier.IR:
            res.append(("LIASSE", libelle_ex, deuxieme_jour_ouvre_apres_1er_mai(a_clot + 1)))

        if dossier.forme_juridique.upper() in SOCIETES_COMMERCIALES:
            ag = _plus_mois(clot, 6)
            res.append(("AG_APPROBATION", libelle_ex, ag))
            res.append(("DEPOT_COMPTES", libelle_ex, _plus_mois(ag, 1)))

    if dossier.imposition == Dossier.IS:
        for n, m in enumerate((3, 6, 9, 12), start=1):
            res.append(("IS_ACOMPTE", f"Acompte IS n°{n} {annee}", report_jour_ouvre(date(annee, m, 15))))

    if dossier.soumis_cfe:
        res.append(("CFE", f"CFE {annee}", report_jour_ouvre(date(annee, 12, 15))))

    return [e for e in res if e[2].year == annee]


@transaction.atomic
def generer_echeances(annee, dossiers=None):
    """Crée les échéances manquantes de l'année. Ne modifie jamais une échéance
    existante (statut, date corrigée à la main…). Renvoie le nombre créé."""
    types = {t.code: t for t in TypeObligation.objects.filter(actif=True)}
    dossiers = dossiers if dossiers is not None else Dossier.objects.filter(actif=True, interne=False)
    existantes = set(
        Echeance.objects.filter(date_limite__year=annee).values_list("dossier_id", "type_obligation_id", "periode")
    )
    a_creer = []
    for d in dossiers:
        for code, periode, limite in echeances_theoriques(d, annee):
            t = types.get(code)
            if t is None or (d.id, t.id, periode) in existantes:
                continue
            a_creer.append(Echeance(dossier=d, type_obligation=t, periode=periode, date_limite=limite))
    Echeance.objects.bulk_create(a_creer, ignore_conflicts=True)
    return len(a_creer)
