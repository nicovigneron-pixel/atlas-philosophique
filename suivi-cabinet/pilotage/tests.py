from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from . import fabrique
from .calculs import Rentabilite
from .echeances import deuxieme_jour_ouvre_apres_1er_mai, echeances_theoriques, generer_echeances
from .imports import COLONNES_DOSSIERS, importer_dossiers, importer_facturation, importer_temps
from .models import Collaborateur, CoutCollaborateur, Dossier, Echeance, LigneTemps, Structure
from .quadra import ErreurExport, lire_journal_temps, lire_journal_ventes

D = Decimal


def temps(initiales="TT", debut=date(2026, 1, 1), fin=date(2026, 1, 31), dossiers=None, total=None):
    dossiers = dossiers or [
        ("000010", "CLIENTA", "CLIENT A", [("01", "SAISIE", 10), ("10", "REVISION", 2.5)]),
        ("000020", "CLIENTB", "CLIENT B", [("05", "JURIDIQUE", 1.5)]),
        ("900001", "CABINET", "CABINET", [("08", "GESTION INTERNE (Absences, Congés ...)", 6)]),
    ]
    return fabrique.journal_temps(initiales, "Camille TEST", debut, fin, dossiers, total=total)


def ventes(mois=1, factures=None, total=None):
    factures = factures or [
        ("000010", "CLIENTA", "CLIENT A", "000001", date(2026, mois, 30), [
            ("HONOTRIM", "Honoraires trimestre", "70600000", 1500, 0),
            ("DEBOURSTTC", "Débours", "46710000", 0, 55.93),
        ]),
        ("000020", "CLIENTB", "CLIENT B", "000002", date(2026, mois, 30), [
            ("CONSTITUTION", "Constitution", "70650000", 900, 0),
        ]),
        ("000010", "CLIENTA", "CLIENT A", "000003", date(2026, mois, 30), [
            ("HONOTRIM", "Avoir", "70600000", -200, 0),
        ]),
    ]
    return fabrique.journal_ventes("900001", "STRUCTURE TEST", 2026, mois, factures, total=total)


class LectureQuadraTests(TestCase):
    def test_journal_temps(self):
        j = lire_journal_temps(temps())
        self.assertEqual((j.initiales, j.date_debut, j.date_fin), ("TT", date(2026, 1, 1), date(2026, 1, 31)))
        self.assertEqual(j.total, D("20"))
        self.assertEqual(len(j.lignes), 4)
        self.assertEqual(j.lignes[1].code_dossier, "000010")
        self.assertEqual(j.lignes[1].code_tache, "10")

    def test_total_incoherent_refuse(self):
        with self.assertRaises(ErreurExport):
            lire_journal_temps(temps(total=21))

    def test_journal_ventes(self):
        j = lire_journal_ventes(ventes())
        self.assertEqual(j.numero_structure, "900001")
        self.assertEqual((j.date_debut, j.date_fin), (date(2026, 1, 1), date(2026, 1, 31)))
        self.assertEqual(j.total_honoraires, D("2200"))
        self.assertEqual(j.total_autres, D("55.93"))
        self.assertEqual(len(j.lignes), 4)

    def test_ventes_total_incoherent_refuse(self):
        with self.assertRaises(ErreurExport):
            lire_journal_ventes(ventes(total=999))

    def test_mauvais_fichier(self):
        with self.assertRaises(ErreurExport):
            lire_journal_temps(ventes())


class Base(TestCase):
    def setUp(self):
        U = get_user_model()
        self.u_assoc = U.objects.create_user("assoc", password="x")
        self.u_collab = U.objects.create_user("collab", password="x")
        self.u_autre = U.objects.create_user("autre", password="x")
        self.assoc = Collaborateur.objects.create(user=self.u_assoc, initiales="AS", prenom="A", nom="S",
                                                  role=Collaborateur.ASSOCIE)
        self.collab = Collaborateur.objects.create(user=self.u_collab, initiales="TT", prenom="Camille", nom="Test")
        self.autre = Collaborateur.objects.create(user=self.u_autre, initiales="XX", prenom="X", nom="X")
        Structure.objects.create(nom="Structure test", numero_dossier_quadra="900001")
        Dossier.objects.create(code="900001", nom="CABINET", interne=True)


class ImportTests(Base):
    def test_import_cree_dossiers_et_lignes(self):
        cr = importer_temps(temps(), "t.xlsx", self.u_collab)
        self.assertEqual(LigneTemps.objects.count(), 4)
        self.assertEqual({d.code for d in cr.nouveaux_dossiers}, {"000010", "000020"})

    def test_collaborateur_ne_peut_pas_deposer_pour_un_autre(self):
        with self.assertRaises(ErreurExport):
            importer_temps(temps(), "t.xlsx", self.u_autre)

    def test_meme_periode_remplace(self):
        importer_temps(temps(), "t.xlsx", self.u_collab)
        cr = importer_temps(temps(), "t.xlsx", self.u_collab)
        self.assertTrue(cr.remplace)
        self.assertEqual(LigneTemps.objects.count(), 4)

    def test_chevauchement_refuse(self):
        importer_temps(temps(), "t.xlsx", self.u_collab)
        with self.assertRaises(ErreurExport):
            importer_temps(temps(debut=date(2026, 1, 15), fin=date(2026, 2, 15)), "t.xlsx", self.u_collab)

    def test_structure_inconnue(self):
        Structure.objects.all().delete()
        with self.assertRaises(ErreurExport):
            importer_facturation(ventes(), "v.xlsx", self.u_assoc)


class ImportDossiersTests(Base):
    def test_colonnes_et_regimes(self):
        from openpyxl import Workbook
        import io
        wb = Workbook(); ws = wb.active
        ws.append(COLONNES_DOSSIERS)
        ws.append(["17", "Cabinet B", "TT", "SA", "RN mensuel", "IS", "31/12", "O", 19, "O"])
        ws.append(["000555", "GAEC du Pré", "", "GAEC", "CA12 agricole", "IR", "30/09", "N", "", ""])
        buf = io.BytesIO(); wb.save(buf); buf.seek(0)
        crees, maj, erreurs = importer_dossiers(buf)
        self.assertEqual((crees, erreurs), (2, []))
        b = Dossier.objects.get(code="000017")  # zéros initiaux rétablis
        self.assertTrue(b.interne)
        self.assertEqual(b.responsable, self.collab)
        g = Dossier.objects.get(code="000555")
        self.assertEqual((g.regime_tva, g.cloture_jour, g.cloture_mois, g.interne), (Dossier.TVA_RSA, 30, 9, False))


class RentabiliteTests(Base):
    def test_calcul(self):
        CoutCollaborateur.objects.create(collaborateur=self.collab, annee=2026, cout_employeur_annuel=D("48000"))
        importer_temps(temps(), "t.xlsx", self.u_collab)
        importer_facturation(ventes(), "v.xlsx", self.u_assoc)
        r = Rentabilite(2026)
        p = r.profils[self.collab.id]
        # 1 mois couvert : 48 000 / 12 = 4 000 € ; 14 h productives (6 h internes exclues)
        self.assertEqual(p.heures_totales, D("20"))
        self.assertEqual(p.heures_productives, D("14"))
        self.assertEqual(p.cout_periode, D("4000"))
        # Honoraires hors débours, avoir déduit : 1500 + 900 - 200
        self.assertEqual(r.cabinet.honoraires, D("2200"))
        self.assertAlmostEqual(float(r.cabinet.cout), 4000, places=6)
        a = r.par_dossier[Dossier.objects.get(code="000010").id]
        self.assertEqual(a.honoraires, D("1300"))
        self.assertEqual(a.heures, D("12.5"))
        self.assertAlmostEqual(float(a.marge), 1300 - 12.5 * 4000 / 14, places=6)
        self.assertEqual(r.par_mission["Juridique"].honoraires, D("900"))
        self.assertEqual(r.par_mission["Juridique"].heures, D("1.5"))

    def test_secretariat_sur_dossier_client_est_productif(self):
        CoutCollaborateur.objects.create(collaborateur=self.collab, annee=2026, cout_employeur_annuel=D("12000"))
        importer_temps(temps(dossiers=[
            ("000010", "CLIENTA", "CLIENT A", [("02", "SECRETARIAT", 2)]),
            ("900001", "CABINET", "CABINET", [("02", "SECRETARIAT", 3)]),
        ]), "t.xlsx", self.u_collab)
        p = Rentabilite(2026).profils[self.collab.id]
        self.assertEqual((p.heures_totales, p.heures_productives), (D("5"), D("2")))

    def test_cout_manquant(self):
        importer_temps(temps(), "t.xlsx", self.u_collab)
        r = Rentabilite(2026)
        self.assertTrue(r.cabinet.cout_incomplet)
        self.assertIsNone(r.cabinet.marge)


class EcheancesTests(TestCase):
    def test_deuxieme_jour_ouvre(self):
        self.assertEqual(deuxieme_jour_ouvre_apres_1er_mai(2026), date(2026, 5, 5))  # 1er mai = vendredi

    def test_societe_is_cloture_31_12(self):
        d = Dossier.objects.create(code="1", nom="X", forme_juridique="SARL", imposition=Dossier.IS,
                                   regime_tva=Dossier.TVA_RN_MENSUEL, jour_echeance_tva=19)
        e = {(c, p): dl for c, p, dl in echeances_theoriques(d, 2026)}
        self.assertEqual(e[("LIASSE", "Exercice clos le 31/12/2025")], date(2026, 5, 5))
        self.assertEqual(e[("IS_SOLDE", "Exercice clos le 31/12/2025")], date(2026, 5, 15))
        self.assertEqual(e[("IS_ACOMPTE", "Acompte IS n°1 2026")], date(2026, 3, 16))  # 15/03 = dimanche
        self.assertEqual(e[("TVA_CA3", "TVA 01/2026")], date(2026, 2, 19))
        self.assertEqual(e[("AG_APPROBATION", "Exercice clos le 31/12/2025")], date(2026, 6, 30))
        self.assertEqual(e[("CFE", "CFE 2026")], date(2026, 12, 15))
        self.assertEqual(sum(1 for c, _ in e if c == "TVA_CA3"), 12)

    def test_cloture_decalee(self):
        d = Dossier.objects.create(code="2", nom="Y", forme_juridique="SAS", imposition=Dossier.IS,
                                   cloture_jour=30, cloture_mois=6, soumis_cfe=False)
        e = {(c, p): dl for c, p, dl in echeances_theoriques(d, 2026)}
        self.assertEqual(e[("LIASSE", "Exercice clos le 30/06/2026")], date(2026, 9, 30))
        self.assertEqual(e[("IS_SOLDE", "Exercice clos le 30/06/2026")], date(2026, 10, 15))

    def test_ca12_agricole(self):
        d = Dossier.objects.create(code="4", nom="GAEC", forme_juridique="GAEC", imposition=Dossier.IR,
                                   regime_tva=Dossier.TVA_RSA, soumis_cfe=False)
        codes = [c for c, _, _ in echeances_theoriques(d, 2026)]
        self.assertIn("TVA_CA12", codes)
        self.assertNotIn("TVA_ACOMPTE_RSI", codes)

    def test_generation_idempotente(self):
        d = Dossier.objects.create(code="3", nom="Z", imposition=Dossier.IR, regime_tva=Dossier.TVA_RSI)
        n1 = generer_echeances(2026)
        Echeance.objects.filter(dossier=d).update(statut=Echeance.FAIT)
        n2 = generer_echeances(2026)
        self.assertGreater(n1, 0)
        self.assertEqual(n2, 0)
        self.assertFalse(Echeance.objects.exclude(statut=Echeance.FAIT).exists())


class DroitsTests(Base):
    def setUp(self):
        super().setUp()
        importer_temps(temps(), "t.xlsx", self.u_collab)
        importer_facturation(ventes(), "v.xlsx", self.u_assoc)
        self.dossier_collab = Dossier.objects.get(code="000010")
        self.dossier_collab.responsable = self.collab
        self.dossier_collab.save()
        self.dossier_autre = Dossier.objects.get(code="000020")
        self.dossier_autre.responsable = self.autre
        self.dossier_autre.save()

    def test_associe_voit_tout(self):
        self.client.force_login(self.u_assoc)
        for url in ["/cabinet/?annee=2026", f"/collaborateurs/{self.collab.pk}/", "/dossiers/",
                    f"/dossiers/{self.dossier_autre.pk}/", "/echeances/", "/imports/"]:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_collaborateur_cloisonne(self):
        self.client.force_login(self.u_collab)
        self.assertEqual(self.client.get("/cabinet/").status_code, 403)
        self.assertEqual(self.client.get(f"/collaborateurs/{self.autre.pk}/").status_code, 403)
        self.assertEqual(self.client.get(f"/dossiers/{self.dossier_autre.pk}/").status_code, 404)
        self.assertEqual(self.client.get(f"/collaborateurs/{self.collab.pk}/?annee=2026").status_code, 200)
        page = self.client.get("/dossiers/?annee=2026").content.decode()
        self.assertIn("CLIENT A", page)
        self.assertNotIn("CLIENT B", page)
        self.assertEqual(self.client.get("/imports/modele-dossiers.xlsx").status_code, 403)

    def test_collaborateur_ne_voit_pas_le_detail_par_collaborateur(self):
        self.client.force_login(self.u_collab)
        page = self.client.get(f"/dossiers/{self.dossier_collab.pk}/?annee=2026").content.decode()
        self.assertNotIn("Heures par collaborateur", page)

    def test_anonyme_redirige(self):
        self.assertEqual(self.client.get("/cabinet/").status_code, 302)
