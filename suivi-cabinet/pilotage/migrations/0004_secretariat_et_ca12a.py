"""Secrétariat pointé sur un dossier client = temps du dossier (décision du cabinet) ;
la déclaration annuelle couvre aussi la CA12A agricole."""

from django.db import migrations


def appliquer(apps, schema_editor):
    Mission = apps.get_model("pilotage", "Mission")
    CodeTache = apps.get_model("pilotage", "CodeTache")
    TypeObligation = apps.get_model("pilotage", "TypeObligation")
    compta = Mission.objects.filter(code="COMPTA").first()
    if compta:
        CodeTache.objects.filter(code="02").update(mission=compta)
    TypeObligation.objects.filter(code="TVA_CA12").update(libelle="Déclaration annuelle de TVA (CA12 / CA12A)")


class Migration(migrations.Migration):
    dependencies = [("pilotage", "0003_alter_dossier_regime_tva")]
    operations = [migrations.RunPython(appliquer, migrations.RunPython.noop)]
