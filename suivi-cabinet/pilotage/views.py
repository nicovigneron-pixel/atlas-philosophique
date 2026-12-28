"""Vues.

Droits :
- associé (ou superutilisateur) : tout voir, tout importer ;
- collaborateur : son tableau de bord, les dossiers de son portefeuille, ses
  échéances, le dépôt de ses propres temps. Jamais les données d'un autre
  collaborateur (ni ses heures, ni son coût).
"""

import io
from datetime import date, timedelta
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from openpyxl import Workbook
from openpyxl.styles import Font

from .calculs import Rentabilite
from .echeances import generer_echeances
from .imports import COLONNES_DOSSIERS, importer_dossiers, importer_facturation, importer_temps
from .models import (
    CodeTache,
    Collaborateur,
    CompteVente,
    Dossier,
    Echeance,
    ImportFacturation,
    ImportTemps,
    TypeObligation,
)
from .quadra import ErreurExport

# ------------------------------------------------------------------- utilitaires


def profil(request):
    return getattr(request.user, "collaborateur", None)


def est_associe(request):
    p = profil(request)
    return request.user.is_superuser or (p is not None and p.est_associe)


def associe_requis(vue):
    @wraps(vue)
    @login_required
    def enveloppe(request, *args, **kwargs):
        if not est_associe(request):
            raise PermissionDenied
        return vue(request, *args, **kwargs)

    return enveloppe


def profil_requis(vue):
    """Utilisateur connecté rattaché à une fiche collaborateur (ou superutilisateur)."""

    @wraps(vue)
    @login_required
    def enveloppe(request, *args, **kwargs):
        if profil(request) is None and not request.user.is_superuser:
            return render(request, "pilotage/sans_profil.html", status=403)
        return vue(request, *args, **kwargs)

    return enveloppe


def annee_demandee(request):
    try:
        a = int(request.GET.get("annee", ""))
        if 2000 <= a <= 2100:
            return a
    except ValueError:
        pass
    return date.today().year


def _ctx(request, **kw):
    a = kw.get("annee") or annee_demandee(request)
    kw.setdefault("annee", a)
    kw.setdefault("annees", range(date.today().year + 1, date.today().year - 5, -1))
    kw["associe"] = est_associe(request)
    kw["moi"] = profil(request)
    return kw


def _dossiers_visibles(request):
    if est_associe(request):
        return Dossier.objects.all()
    return Dossier.objects.filter(responsable=profil(request))


# ----------------------------------------------------------------------- accueil


@profil_requis
def accueil(request):
    if est_associe(request):
        return redirect("cabinet")
    return redirect("collaborateur", pk=profil(request).pk)


@associe_requis
def cabinet(request):
    annee = annee_demandee(request)
    r = Rentabilite(annee)
    collabs = []
    for c in Collaborateur.objects.filter(actif=True):
        total, lignes = r.portefeuille(c)
        if lignes or r.profils[c.id].heures_totales:
            collabs.append((c, r.profils[c.id], total, len(lignes)))

    aujourd_hui = date.today()
    ech = Echeance.objects.exclude(statut__in=[Echeance.FAIT, Echeance.NON_APPLICABLE])
    alertes = {
        "dossiers_sans_responsable": Dossier.objects.filter(responsable__isnull=True, interne=False, actif=True).count(),
        "codes_a_classer": CodeTache.objects.filter(mission__isnull=True).count(),
        "comptes_a_classer": CompteVente.objects.filter(mission__isnull=True, exclu_du_ca=False).count(),
        "collabs_sans_cout": [
            c for c in Collaborateur.objects.filter(actif=True)
            if r.profils[c.id].heures_totales and r.profils[c.id].cout_annuel is None
        ],
        "echeances_en_retard": ech.filter(date_limite__lt=aujourd_hui).count(),
        "echeances_15j": ech.filter(date_limite__range=(aujourd_hui, aujourd_hui + timedelta(days=15))).count(),
    }
    dossiers = r.lignes_dossiers()
    avec_marge = [x for x in dossiers if x[1].taux_marge is not None and x[1].honoraires > 0]
    return render(
        request,
        "pilotage/cabinet.html",
        _ctx(
            request,
            annee=annee,
            r=r,
            collabs=collabs,
            missions=r.missions(),
            alertes=alertes,
            moins_rentables=sorted(avec_marge, key=lambda x: x[1].taux_marge)[:10],
            sans_honoraires=[x for x in dossiers if x[1].honoraires <= 0 and x[1].heures > 0][:10],
        ),
    )


@profil_requis
def collaborateur(request, pk):
    c = get_object_or_404(Collaborateur, pk=pk)
    if not est_associe(request) and profil(request) != c:
        raise PermissionDenied
    annee = annee_demandee(request)
    r = Rentabilite(annee)
    total, lignes = r.portefeuille(c)
    aujourd_hui = date.today()
    echeances = (
        Echeance.objects.filter(dossier__responsable=c)
        .exclude(statut__in=[Echeance.FAIT, Echeance.NON_APPLICABLE])
        .filter(date_limite__lte=aujourd_hui + timedelta(days=30))
        .select_related("dossier", "type_obligation")[:50]
    )
    imports = c.imports_temps.filter(date_debut__year=annee).order_by("date_debut")
    mois_deposes = r.profils[c.id].mois_couverts
    mois = [(m, m in mois_deposes) for m in range(1, 13)]
    return render(
        request,
        "pilotage/collaborateur.html",
        _ctx(
            request, annee=annee, c=c, p=r.profils[c.id], total=total, lignes=lignes,
            echeances=echeances, imports=imports, mois=mois, aujourd_hui=aujourd_hui,
        ),
    )


# ----------------------------------------------------------------------- dossiers


@profil_requis
def dossiers(request):
    annee = annee_demandee(request)
    r = Rentabilite(annee)
    visibles = set(_dossiers_visibles(request).values_list("id", flat=True))
    lignes = r.lignes_dossiers(visibles)
    q = request.GET.get("q", "").strip().lower()
    if q:
        lignes = [x for x in lignes if q in x[0].nom.lower() or q in x[0].code]
    return render(request, "pilotage/dossiers.html", _ctx(request, annee=annee, lignes=lignes, q=q))


@profil_requis
def dossier(request, pk):
    d = get_object_or_404(_dossiers_visibles(request), pk=pk)
    annee = annee_demandee(request)
    r = Rentabilite(annee)
    agg, par_mission, par_collab, factures = r.detail_dossier(d)
    echeances = d.echeances.filter(date_limite__year=annee).select_related("type_obligation")
    return render(
        request,
        "pilotage/dossier.html",
        _ctx(
            request, annee=annee, d=d, agg=agg, par_mission=sorted(par_mission.items(), key=lambda x: -x[1]),
            par_collab=par_collab, factures=factures, echeances=echeances,
        ),
    )


# ---------------------------------------------------------------------- échéances


@profil_requis
def echeances(request):
    aujourd_hui = date.today()
    qs = Echeance.objects.filter(dossier__in=_dossiers_visibles(request)).select_related(
        "dossier", "dossier__responsable", "type_obligation"
    )
    vue = request.GET.get("vue", "a_venir")
    if vue == "retard":
        qs = qs.filter(date_limite__lt=aujourd_hui).exclude(statut__in=[Echeance.FAIT, Echeance.NON_APPLICABLE])
    elif vue == "a_venir":
        qs = qs.filter(date_limite__range=(aujourd_hui, aujourd_hui + timedelta(days=45))).exclude(
            statut__in=[Echeance.FAIT, Echeance.NON_APPLICABLE]
        )
    elif vue == "faites":
        qs = qs.filter(statut__in=[Echeance.FAIT, Echeance.NON_APPLICABLE]).order_by("-date_limite")
    else:  # toutes, sur l'année choisie
        qs = qs.filter(date_limite__year=annee_demandee(request))

    type_choisi = request.GET.get("type", "")
    if type_choisi:
        qs = qs.filter(type_obligation__code=type_choisi)
    resp = request.GET.get("responsable", "")
    if resp and est_associe(request):
        qs = qs.filter(dossier__responsable_id=resp) if resp != "aucun" else qs.filter(dossier__responsable__isnull=True)

    return render(
        request,
        "pilotage/echeances.html",
        _ctx(
            request, echeances=qs[:500], vue=vue, aujourd_hui=aujourd_hui, statuts=Echeance.STATUTS,
            types=TypeObligation.objects.all(), type_choisi=type_choisi, resp=resp,
            collaborateurs=Collaborateur.objects.filter(actif=True),
        ),
    )


@require_POST
@profil_requis
def echeance_statut(request, pk):
    e = get_object_or_404(Echeance.objects.filter(dossier__in=_dossiers_visibles(request)), pk=pk)
    statut = request.POST.get("statut")
    if statut not in dict(Echeance.STATUTS):
        raise PermissionDenied
    e.statut = statut
    if e.cloturee:
        e.fait_le = e.fait_le or date.today()
        e.fait_par = e.fait_par or profil(request)
    else:
        e.fait_le = e.fait_par = None
    e.commentaire = request.POST.get("commentaire", e.commentaire)[:255]
    e.save()
    return redirect(request.POST.get("suivant") or "echeances")


@require_POST
@associe_requis
def echeances_generer(request):
    try:
        annee = int(request.POST.get("annee"))
    except (TypeError, ValueError):
        annee = date.today().year
    n = generer_echeances(annee)
    messages.success(request, f"{n} échéance(s) créée(s) pour {annee}. Les échéances existantes n'ont pas été modifiées.")
    return redirect(f"/echeances/?vue=toutes&annee={annee}")


# ------------------------------------------------------------------------ imports


@profil_requis
def imports(request):
    associe = est_associe(request)
    if request.method == "POST":
        sorte = request.POST.get("sorte")
        fichier = request.FILES.get("fichier")
        if not fichier:
            messages.error(request, "Choisissez un fichier.")
            return redirect("imports")
        if sorte != "temps" and not associe:
            raise PermissionDenied
        try:
            if sorte == "temps":
                cr = importer_temps(fichier, fichier.name, request.user)
                imp = cr.objet
                messages.success(
                    request,
                    f"Temps de {imp.collaborateur} du {imp.date_debut:%d/%m/%Y} au {imp.date_fin:%d/%m/%Y} : "
                    f"{imp.total_controle} h importées (total contrôlé)"
                    + (" — l'import précédent de cette période a été remplacé." if cr.remplace else "."),
                )
            elif sorte == "facturation":
                cr = importer_facturation(fichier, fichier.name, request.user)
                imp = cr.objet
                messages.success(
                    request,
                    f"Facturation {imp.structure} {imp.date_debut:%m/%Y} : {imp.total_honoraires_controle} € HT "
                    f"d'honoraires importés (total contrôlé)"
                    + (" — l'import précédent de cette période a été remplacé." if cr.remplace else "."),
                )
            elif sorte == "dossiers":
                crees, maj, erreurs = importer_dossiers(fichier)
                messages.success(request, f"Dossiers : {crees} créé(s), {maj} mis à jour.")
                for e in erreurs[:20]:
                    messages.warning(request, e)
                return redirect("imports")
            else:
                raise PermissionDenied
        except ErreurExport as e:
            messages.error(request, f"Import refusé : {e}")
            return redirect("imports")
        if cr.nouveaux_dossiers and associe:
            messages.warning(
                request,
                f"{len(cr.nouveaux_dossiers)} nouveau(x) dossier(s) créé(s), sans responsable : "
                + ", ".join(str(d) for d in cr.nouveaux_dossiers[:8])
                + ("…" if len(cr.nouveaux_dossiers) > 8 else ""),
            )
        if cr.nouveaux_codes and associe:
            messages.warning(
                request,
                "Nouveaux codes à rattacher à une mission (administration) : "
                + ", ".join(str(c) for c in cr.nouveaux_codes),
            )
        return redirect("imports")

    if associe:
        temps = ImportTemps.objects.select_related("collaborateur", "importe_par")[:100]
        factu = ImportFacturation.objects.select_related("structure", "importe_par")[:100]
    else:
        temps = ImportTemps.objects.filter(collaborateur=profil(request))[:100]
        factu = []
    return render(request, "pilotage/imports.html", _ctx(request, imports_temps=temps, imports_factu=factu))


@require_POST
@profil_requis
def import_supprimer(request, sorte, pk):
    if sorte == "temps":
        imp = get_object_or_404(ImportTemps, pk=pk)
        if not (est_associe(request) or imp.collaborateur == profil(request)):
            raise PermissionDenied
    elif sorte == "facturation" and est_associe(request):
        imp = get_object_or_404(ImportFacturation, pk=pk)
    else:
        raise PermissionDenied
    libelle = str(imp)
    imp.delete()
    messages.success(request, f"Import supprimé : {libelle}.")
    return redirect("imports")


@associe_requis
def modele_dossiers(request):
    """Modèle Excel prérempli avec les dossiers existants."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Dossiers"
    ws.append(COLONNES_DOSSIERS)
    for c in ws[1]:
        c.font = Font(bold=True)
    libelles_tva = {
        Dossier.TVA_AUCUNE: "Franchise", Dossier.TVA_RN_MENSUEL: "RN mensuel",
        Dossier.TVA_RN_TRIMESTRIEL: "RN trimestriel", Dossier.TVA_RSI: "RSI", Dossier.TVA_RSA: "RSA",
    }
    for d in Dossier.objects.select_related("responsable"):
        ws.append([
            d.code, d.nom, d.responsable.initiales if d.responsable else "", d.forme_juridique,
            libelles_tva.get(d.regime_tva, ""), d.imposition.upper(),
            f"{d.cloture_jour:02d}/{d.cloture_mois:02d}", "O" if d.soumis_cfe else "N", d.jour_echeance_tva,
            "O" if d.interne else "N",
        ])
    for col, largeur in zip("ABCDEFGHIJ", (10, 40, 22, 16, 16, 18, 15, 10, 18, 13)):
        ws.column_dimensions[col].width = largeur
    for cell in ws["A"][1:]:
        cell.number_format = "@"  # garder les zéros initiaux des codes
    aide = wb.create_sheet("Aide")
    for ligne in [
        ["Colonne", "Valeurs acceptées"],
        ["Responsable", "Initiales Quadra du collaborateur (ex. CD)"],
        ["Régime TVA", "Franchise, RN mensuel, RN trimestriel, RSI (CA12), RSA (CA12 agricole)"],
        ["Imposition", "IS ou IR"],
        ["Clôture", "JJ/MM, ex. 31/12"],
        ["CFE", "O ou N"],
        ["Jour échéance TVA", "Jour du mois fixé par la DGFiP (15 à 24), 15 par défaut"],
        ["Interne", "O pour les dossiers des structures du cabinet (leurs temps sont des temps internes)"],
        ["", "Une cellule vide ne modifie pas l'information déjà enregistrée."],
    ]:
        aide.append(ligne)
    buf = io.BytesIO()
    wb.save(buf)
    rep = HttpResponse(
        buf.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    rep["Content-Disposition"] = 'attachment; filename="dossiers.xlsx"'
    return rep
