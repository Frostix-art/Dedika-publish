"""Repara texto UTF-8 que fue leido como Windows-1252 ("Así" -> "AsÃ­", "ÉTER" -> "Ã‰TER")."""
import re

_SOSPECHA = re.compile("[\u00c2\u00c3][\u0080-\u00bf\u0152\u0153\u0160\u0161\u0178\u017d\u017e\u0192\u02c6\u02dc\u2013\u2014\u2018-\u201e\u2020-\u2022\u2026\u2030\u2039\u203a\u20ac\u2122]|\u00c3(?![\u0080-\u00bf])|\u00e2[\u0080-\u00bf\u20ac]")


def arreglar(texto):
    """Devuelve el texto corregido; si ya esta bien, lo devuelve igual."""
    if not isinstance(texto, str) or not _SOSPECHA.search(texto):
        return texto
    actual = texto
    for _ in range(3):  # puede estar roto varias veces seguidas
        try:
            nuevo = actual.encode("cp1252").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            # Caso tipico cuando se perdio el caracter invisible: "AsÃ Se" -> "Así Se"
            nuevo = re.sub("\u00c3(?![\u0080-\u00bf\u0152\u2018-\u203a\u20ac\u2122\u0160\u017d\u0178\u02c6\u02dc\u0192\u00a0-\u00bf])", "\u00ed", actual)
            if nuevo == actual:
                break
        if nuevo == actual:
            break
        actual = nuevo
        if not _SOSPECHA.search(actual):
            break
    return actual
