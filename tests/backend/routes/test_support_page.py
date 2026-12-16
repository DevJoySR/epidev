"""Vérifie la page d'assistance commune (`backend/routes/support_page.py`)."""

import re
from pathlib import Path

import pytest

from backend.routes.support_page import SupportSpace


def offered_categories(app, template_name):
    # valeurs des options de la liste « Catégorie » du formulaire
    template = Path(app.template_folder) / template_name
    select = re.search(
        r'<select[^>]*name="category".*?</select>',
        template.read_text(encoding="utf-8"),
        re.S,
    ).group(0)
    return set(re.findall(r'<option value="([^"]+)"', select))


@pytest.mark.parametrize("space", list(SupportSpace))
def test_each_space_accepts_exactly_the_categories_of_its_form(app, space):
    # une option du gabarit refusée par la vue rendrait le formulaire
    # inutilisable ; une catégorie hors formulaire viendrait d'une requête
    # fabriquée
    assert (
        offered_categories(app, space.value.list_template)
        == space.value.categories
    )


@pytest.mark.parametrize("space", list(SupportSpace))
def test_each_space_form_carries_a_csrf_token(app, space):
    template = Path(app.template_folder) / space.value.list_template
    assert 'name="csrf_token" value="{{ get_csrf_token() }}"' in (
        template.read_text(encoding="utf-8")
    )
