from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path

from pilotage import views

admin.site.site_header = "Suivi cabinet — administration"
admin.site.site_title = "Suivi cabinet"

urlpatterns = [
    path("", views.accueil, name="accueil"),
    path("cabinet/", views.cabinet, name="cabinet"),
    path("collaborateurs/<int:pk>/", views.collaborateur, name="collaborateur"),
    path("dossiers/", views.dossiers, name="dossiers"),
    path("dossiers/<int:pk>/", views.dossier, name="dossier"),
    path("echeances/", views.echeances, name="echeances"),
    path("echeances/<int:pk>/statut/", views.echeance_statut, name="echeance_statut"),
    path("echeances/generer/", views.echeances_generer, name="echeances_generer"),
    path("imports/", views.imports, name="imports"),
    path("imports/<str:sorte>/<int:pk>/supprimer/", views.import_supprimer, name="import_supprimer"),
    path("imports/modele-dossiers.xlsx", views.modele_dossiers, name="modele_dossiers"),
    path("connexion/", auth_views.LoginView.as_view(template_name="pilotage/connexion.html"), name="login"),
    path("deconnexion/", auth_views.LogoutView.as_view(), name="logout"),
    path("admin/", admin.site.urls),
]
