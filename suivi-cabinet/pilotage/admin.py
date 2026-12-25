"""Administration (réservée aux associés) : référentiels et paramétrage."""

from django.contrib import admin

from .models import (
    CodeTache,
    Collaborateur,
    CompteVente,
    CoutCollaborateur,
    Dossier,
    Echeance,
    ImportFacturation,
    ImportTemps,
    Mission,
    Structure,
    TypeObligation,
)


@admin.register(Structure)
class StructureAdmin(admin.ModelAdmin):
    list_display = ("nom", "numero_dossier_quadra")


@admin.register(Mission)
class MissionAdmin(admin.ModelAdmin):
    list_display = ("libelle", "code", "interne", "ordre")
    list_editable = ("interne", "ordre")


@admin.register(CodeTache)
class CodeTacheAdmin(admin.ModelAdmin):
    list_display = ("code", "libelle", "mission")
    list_editable = ("mission",)
    list_filter = (("mission", admin.EmptyFieldListFilter), "mission")
    search_fields = ("code", "libelle")


@admin.register(CompteVente)
class CompteVenteAdmin(admin.ModelAdmin):
    list_display = ("compte", "libelle", "mission", "exclu_du_ca")
    list_editable = ("mission", "exclu_du_ca")
    list_filter = (("mission", admin.EmptyFieldListFilter), "exclu_du_ca")


class CoutInline(admin.TabularInline):
    model = CoutCollaborateur
    extra = 1


@admin.register(Collaborateur)
class CollaborateurAdmin(admin.ModelAdmin):
    list_display = ("__str__", "initiales", "role", "user", "actif")
    list_filter = ("role", "actif")
    inlines = [CoutInline]
    autocomplete_fields = ("user",)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        # Un associé administre le logiciel ; un collaborateur n'a pas accès à l'administration.
        if obj.user and not obj.user.is_superuser:
            obj.user.is_staff = obj.est_associe
            obj.user.save(update_fields=["is_staff"])


@admin.register(Dossier)
class DossierAdmin(admin.ModelAdmin):
    list_display = ("code", "nom", "responsable", "forme_juridique", "regime_tva", "imposition", "interne", "actif")
    list_editable = ("responsable",)
    list_filter = (("responsable", admin.EmptyFieldListFilter), "responsable", "regime_tva", "imposition", "interne", "actif")
    search_fields = ("code", "nom", "identifiant")
    fieldsets = (
        (None, {"fields": ("code", "identifiant", "nom", "responsable", "interne", "actif")}),
        ("Paramètres des échéances", {
            "fields": ("forme_juridique", "regime_tva", "imposition", ("cloture_jour", "cloture_mois"),
                       "soumis_cfe", "jour_echeance_tva"),
        }),
    )


@admin.register(TypeObligation)
class TypeObligationAdmin(admin.ModelAdmin):
    list_display = ("libelle", "code", "mission", "actif")
    list_editable = ("actif",)


@admin.register(Echeance)
class EcheanceAdmin(admin.ModelAdmin):
    list_display = ("dossier", "type_obligation", "periode", "date_limite", "statut")
    list_filter = ("statut", "type_obligation", "dossier__responsable")
    search_fields = ("dossier__nom", "dossier__code")
    date_hierarchy = "date_limite"


@admin.register(ImportTemps)
class ImportTempsAdmin(admin.ModelAdmin):
    list_display = ("collaborateur", "date_debut", "date_fin", "total_controle", "importe_par", "importe_le")
    list_filter = ("collaborateur",)

    def has_add_permission(self, request):
        return False  # les imports passent par l'écran d'import (contrôles)


@admin.register(ImportFacturation)
class ImportFacturationAdmin(admin.ModelAdmin):
    list_display = ("structure", "date_debut", "date_fin", "total_honoraires_controle", "importe_par", "importe_le")

    def has_add_permission(self, request):
        return False
