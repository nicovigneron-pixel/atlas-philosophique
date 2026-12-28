"""Modèle de données du suivi interne du cabinet.

Principes :
- Les temps et la facturation viennent de Quadra (exports Excel) : on ne stocke
  que les lignes extraites, rattachées à un import, pour pouvoir annuler ou
  remplacer un import complet.
- La rentabilité n'est jamais stockée : elle est recalculée (voir calculs.py).
- Les missions regroupent codes tâches (temps) et comptes de vente (facturation)
  via des tables de correspondance modifiables par l'associé.
"""

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class Structure(models.Model):
    """Entité juridique du groupe (les dossiers clients peuvent être communs)."""

    nom = models.CharField(max_length=120)
    numero_dossier_quadra = models.CharField(
        "n° de dossier Quadra",
        max_length=20,
        unique=True,
        help_text="Numéro en tête des exports de facturation (ex. 012345).",
    )

    class Meta:
        ordering = ["nom"]

    def __str__(self):
        return self.nom


class Mission(models.Model):
    code = models.CharField(max_length=20, unique=True)
    libelle = models.CharField("libellé", max_length=80)
    interne = models.BooleanField(
        default=False,
        help_text="Temps internes (absences, formation, secrétariat…) : exclus de la rentabilité.",
    )
    ordre = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["ordre", "libelle"]

    def __str__(self):
        return self.libelle


class CodeTache(models.Model):
    """Code tâche des temps Quadra (01 SAISIE, 10 REVISION…)."""

    code = models.CharField(max_length=20, unique=True)
    libelle = models.CharField("libellé", max_length=120)
    mission = models.ForeignKey(
        Mission, null=True, blank=True, on_delete=models.SET_NULL,
        help_text="Vide = à classer (les heures sont alors comptées en « non affecté »).",
    )

    class Meta:
        ordering = ["code"]
        verbose_name = "code tâche"

    def __str__(self):
        return f"{self.code} {self.libelle}"


class CompteVente(models.Model):
    """Compte de produit de la facturation Quadra (70600000…)."""

    compte = models.CharField(max_length=20, unique=True)
    libelle = models.CharField("libellé", max_length=120, blank=True)
    mission = models.ForeignKey(Mission, null=True, blank=True, on_delete=models.SET_NULL)
    exclu_du_ca = models.BooleanField(
        "exclu du CA", default=False,
        help_text="Débours et refacturations : non comptés dans les honoraires.",
    )

    class Meta:
        ordering = ["compte"]
        verbose_name = "compte de vente"
        verbose_name_plural = "comptes de vente"

    def __str__(self):
        return f"{self.compte} {self.libelle}".strip()


class Collaborateur(models.Model):
    ASSOCIE = "associe"
    COLLABORATEUR = "collaborateur"
    ROLES = [(ASSOCIE, "Associé (accès complet)"), (COLLABORATEUR, "Collaborateur (son suivi uniquement)")]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="collaborateur",
    )
    initiales = models.CharField(
        max_length=10, unique=True,
        help_text="Initiales Quadra, telles qu'en tête du journal des temps (ex. CD).",
    )
    prenom = models.CharField("prénom", max_length=60)
    nom = models.CharField(max_length=60)
    role = models.CharField("rôle", max_length=20, choices=ROLES, default=COLLABORATEUR)
    actif = models.BooleanField(default=True)

    class Meta:
        ordering = ["nom", "prenom"]

    def __str__(self):
        return f"{self.prenom} {self.nom}"

    @property
    def est_associe(self):
        return self.role == self.ASSOCIE


class CoutCollaborateur(models.Model):
    """Coût employeur total annuel (salaire brut + charges patronales…)."""

    collaborateur = models.ForeignKey(Collaborateur, on_delete=models.CASCADE, related_name="couts")
    annee = models.PositiveSmallIntegerField("année")
    cout_employeur_annuel = models.DecimalField("coût employeur annuel (€)", max_digits=10, decimal_places=2)

    class Meta:
        ordering = ["-annee"]
        unique_together = [("collaborateur", "annee")]
        verbose_name = "coût employeur"
        verbose_name_plural = "coûts employeur"

    def __str__(self):
        return f"{self.collaborateur} {self.annee}"


class Dossier(models.Model):
    TVA_AUCUNE = "aucune"
    TVA_RN_MENSUEL = "rn_mensuel"
    TVA_RN_TRIMESTRIEL = "rn_trimestriel"
    TVA_RSI = "rsi"
    TVA_RSA = "rsa"
    REGIMES_TVA = [
        (TVA_AUCUNE, "Non redevable / franchise"),
        (TVA_RN_MENSUEL, "Réel normal mensuel (CA3)"),
        (TVA_RN_TRIMESTRIEL, "Réel normal trimestriel (CA3)"),
        (TVA_RSI, "Réel simplifié (CA12)"),
        (TVA_RSA, "Simplifié agricole (CA12A)"),
    ]
    IS = "is"
    IR = "ir"
    IMPOSITIONS = [(IS, "Impôt sur les sociétés"), (IR, "Impôt sur le revenu")]

    code = models.CharField(max_length=20, unique=True, help_text="Code client Quadra (ex. 017180).")
    identifiant = models.CharField(max_length=60, blank=True)
    nom = models.CharField(max_length=200)
    responsable = models.ForeignKey(
        Collaborateur, null=True, blank=True, on_delete=models.SET_NULL, related_name="portefeuille",
    )
    interne = models.BooleanField(
        default=False, help_text="Dossier du cabinet lui-même : ses temps sont des temps internes.",
    )
    actif = models.BooleanField(default=True)

    # Paramètres utilisés pour générer les échéances.
    forme_juridique = models.CharField(max_length=30, blank=True, help_text="SARL, SAS, EI, SCI…")
    regime_tva = models.CharField("régime TVA", max_length=20, choices=REGIMES_TVA, blank=True)
    imposition = models.CharField(max_length=2, choices=IMPOSITIONS, blank=True)
    cloture_jour = models.PositiveSmallIntegerField(
        "jour de clôture", default=31, validators=[MinValueValidator(1), MaxValueValidator(31)],
    )
    cloture_mois = models.PositiveSmallIntegerField(
        "mois de clôture", default=12, validators=[MinValueValidator(1), MaxValueValidator(12)],
    )
    soumis_cfe = models.BooleanField("soumis à la CFE", default=True)
    jour_echeance_tva = models.PositiveSmallIntegerField(
        "jour d'échéance TVA", default=15, validators=[MinValueValidator(1), MaxValueValidator(31)],
        help_text="Jour du mois fixé par la DGFiP pour ce dossier (entre le 15 et le 24). "
        "15 par défaut, la date la plus prudente.",
    )

    class Meta:
        ordering = ["nom"]

    def __str__(self):
        return f"{self.code} {self.nom}"


class ImportTemps(models.Model):
    """Un journal des temps Quadra déposé pour un collaborateur et une période."""

    collaborateur = models.ForeignKey(Collaborateur, on_delete=models.PROTECT, related_name="imports_temps")
    date_debut = models.DateField("du")
    date_fin = models.DateField("au")
    total_controle = models.DecimalField("total d'heures de l'export", max_digits=10, decimal_places=2)
    nom_fichier = models.CharField(max_length=255)
    importe_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    importe_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date_debut"]
        verbose_name = "import de temps"
        verbose_name_plural = "imports de temps"

    def __str__(self):
        return f"Temps {self.collaborateur} {self.date_debut:%d/%m/%Y}–{self.date_fin:%d/%m/%Y}"


class LigneTemps(models.Model):
    import_temps = models.ForeignKey(ImportTemps, on_delete=models.CASCADE, related_name="lignes")
    dossier = models.ForeignKey(Dossier, on_delete=models.PROTECT, related_name="temps")
    code_tache = models.ForeignKey(CodeTache, on_delete=models.PROTECT)
    heures = models.DecimalField(max_digits=8, decimal_places=2)


class ImportFacturation(models.Model):
    """Un journal des ventes Quadra Gestion Interne pour une structure et une période."""

    structure = models.ForeignKey(Structure, on_delete=models.PROTECT, related_name="imports")
    date_debut = models.DateField("du")
    date_fin = models.DateField("au")
    total_honoraires_controle = models.DecimalField(max_digits=12, decimal_places=2)
    total_autres_controle = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    nom_fichier = models.CharField(max_length=255)
    importe_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    importe_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date_debut"]
        verbose_name = "import de facturation"
        verbose_name_plural = "imports de facturation"

    def __str__(self):
        return f"Facturation {self.structure} {self.date_debut:%m/%Y}–{self.date_fin:%m/%Y}"


class LigneFacture(models.Model):
    import_facturation = models.ForeignKey(ImportFacturation, on_delete=models.CASCADE, related_name="lignes")
    dossier = models.ForeignKey(Dossier, on_delete=models.PROTECT, related_name="factures")
    numero_facture = models.CharField(max_length=30)
    date = models.DateField()
    article = models.CharField(max_length=60, blank=True)
    libelle = models.CharField("libellé", max_length=200, blank=True)
    compte = models.ForeignKey(CompteVente, on_delete=models.PROTECT)
    montant_ht = models.DecimalField("HT honoraires", max_digits=12, decimal_places=2, default=0)
    montant_autres = models.DecimalField("HT autres", max_digits=12, decimal_places=2, default=0)


class TypeObligation(models.Model):
    code = models.CharField(max_length=30, unique=True)
    libelle = models.CharField("libellé", max_length=120)
    mission = models.ForeignKey(Mission, null=True, blank=True, on_delete=models.SET_NULL)
    actif = models.BooleanField(
        default=True, help_text="Décocher pour ne plus générer ce type d'échéance.",
    )

    class Meta:
        ordering = ["libelle"]
        verbose_name = "type d'obligation"
        verbose_name_plural = "types d'obligation"

    def __str__(self):
        return self.libelle


class Echeance(models.Model):
    A_FAIRE = "a_faire"
    EN_COURS = "en_cours"
    FAIT = "fait"
    NON_APPLICABLE = "na"
    STATUTS = [
        (A_FAIRE, "À faire"),
        (EN_COURS, "En cours"),
        (FAIT, "Fait"),
        (NON_APPLICABLE, "Non applicable"),
    ]

    dossier = models.ForeignKey(Dossier, on_delete=models.CASCADE, related_name="echeances")
    type_obligation = models.ForeignKey(TypeObligation, on_delete=models.PROTECT)
    periode = models.CharField("période", max_length=60, help_text="Ex. « TVA 03/2027 », « Exercice 2026 ».")
    date_limite = models.DateField("date limite")
    statut = models.CharField(max_length=10, choices=STATUTS, default=A_FAIRE)
    fait_le = models.DateField(null=True, blank=True)
    fait_par = models.ForeignKey(Collaborateur, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    commentaire = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["date_limite", "dossier__nom"]
        unique_together = [("dossier", "type_obligation", "periode")]
        verbose_name = "échéance"

    def __str__(self):
        return f"{self.dossier} — {self.type_obligation} — {self.periode}"

    @property
    def cloturee(self):
        return self.statut in (self.FAIT, self.NON_APPLICABLE)
