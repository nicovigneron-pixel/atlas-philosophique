"""Paramétrage initial, tiré des exports Quadra du cabinet. Tout est modifiable
ensuite dans l'administration."""

from django.db import migrations

MISSIONS = [
    ("COMPTA", "Comptabilité / bilan", False, 1),
    ("SOCIAL", "Social", False, 2),
    ("JURIDIQUE", "Juridique", False, 3),
    ("INTERNE", "Temps internes", True, 9),
]
CODES_TACHES = [
    ("01", "SAISIE", "COMPTA"),
    ("02", "SECRETARIAT", "COMPTA"),  # sur un dossier interne, reste interne
    ("05", "JURIDIQUE", "JURIDIQUE"),
    ("06", "DEPLACEMENT", "COMPTA"),
    ("07", "GESTION DOSSIER CLIENT", "COMPTA"),
    ("08", "GESTION INTERNE (Absences, Congés ...)", "INTERNE"),
    ("10", "REVISION", "COMPTA"),
    ("11", "TELEPHONE", "COMPTA"),
    ("R12", "FORMATION", "INTERNE"),
]
COMPTES = [
    ("70600000", "PRESTATIONS DE SERVICES", "COMPTA", False),
    ("70601900", "PRESTATIONS SOCIALES", "SOCIAL", False),
    ("70620000", "DEBOURS FT.PAPETERIE (télétransmissions sociales)", "SOCIAL", False),
    ("70630000", "TELEDECLARATIONS FISCALES", "COMPTA", False),
    ("70650000", "HONORAIRES JURIDIQUES", "JURIDIQUE", False),
    ("46710000", "DEBOURS CABINET", None, True),
]
TYPES = [
    ("TVA_CA3", "Déclaration de TVA (CA3)", "COMPTA"),
    ("TVA_CA12", "Déclaration annuelle de TVA (CA12)", "COMPTA"),
    ("TVA_ACOMPTE_RSI", "Acompte de TVA (réel simplifié)", "COMPTA"),
    ("IS_ACOMPTE", "Acompte d'IS", "COMPTA"),
    ("IS_SOLDE", "Solde d'IS (2572)", "COMPTA"),
    ("LIASSE", "Liasse fiscale / déclaration de résultat", "COMPTA"),
    ("CFE", "CFE", "COMPTA"),
    ("AG_APPROBATION", "Approbation des comptes", "JURIDIQUE"),
    ("DEPOT_COMPTES", "Dépôt des comptes au greffe", "JURIDIQUE"),
]


def charger(apps, schema_editor):
    Mission = apps.get_model("pilotage", "Mission")
    CodeTache = apps.get_model("pilotage", "CodeTache")
    CompteVente = apps.get_model("pilotage", "CompteVente")
    TypeObligation = apps.get_model("pilotage", "TypeObligation")
    m = {}
    for code, lib, interne, ordre in MISSIONS:
        m[code], _ = Mission.objects.get_or_create(code=code, defaults=dict(libelle=lib, interne=interne, ordre=ordre))
    for code, lib, mission in CODES_TACHES:
        CodeTache.objects.get_or_create(code=code, defaults=dict(libelle=lib, mission=m[mission]))
    for compte, lib, mission, exclu in COMPTES:
        CompteVente.objects.get_or_create(
            compte=compte, defaults=dict(libelle=lib, mission=m.get(mission), exclu_du_ca=exclu)
        )
    for code, lib, mission in TYPES:
        TypeObligation.objects.get_or_create(code=code, defaults=dict(libelle=lib, mission=m[mission]))


class Migration(migrations.Migration):
    dependencies = [("pilotage", "0001_initial")]
    operations = [migrations.RunPython(charger, migrations.RunPython.noop)]
