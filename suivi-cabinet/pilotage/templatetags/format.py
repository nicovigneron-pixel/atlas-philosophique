"""Formats d'affichage à la française (espace insécable pour les milliers)."""

from decimal import Decimal

from django import template

register = template.Library()
TIRET = "—"


def _fr(valeur, decimales):
    s = f"{valeur:,.{decimales}f}"
    return s.replace(",", "\u202f").replace(".", ",")


@register.filter
def euros(v):
    return TIRET if v is None else _fr(Decimal(v), 0) + "\u00a0€"


@register.filter
def euros2(v):
    return TIRET if v is None else _fr(Decimal(v), 2) + "\u00a0€"


@register.filter
def heures(v):
    if v is None:
        return TIRET
    v = Decimal(v)
    if v == v.to_integral():
        return _fr(v, 0) + "\u00a0h"
    return _fr(v, 2).rstrip("0") + "\u00a0h"


@register.filter
def pct(v):
    return TIRET if v is None else _fr(Decimal(v), 1) + "\u00a0%"


@register.filter
def classe_marge(v):
    """Classe CSS selon le taux de marge (seuils indicatifs)."""
    if v is None:
        return "neutre"
    return "mauvais" if v < 0 else ("moyen" if v < 20 else "bon")


@register.filter
def nom_mois(m):
    return ["", "janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."][m]
