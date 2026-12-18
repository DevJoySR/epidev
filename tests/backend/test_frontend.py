"""Vérifie les gabarits et fichiers statiques de `src/frontend/` : menu adaptatif, navigation et accessibilité."""
import colorsys
import hashlib
import re
from contextlib import closing
from http import HTTPStatus
from pathlib import Path

import pytest

from backend.security import UserLevel
from common.database import get_connection

FRONTEND_FOLDER = Path(__file__).resolve().parents[2] / "src" / "frontend"
STUDENT, TEACHER, ADMIN = UserLevel.STUDENT, UserLevel.TEACHER, UserLevel.ADMIN
SPACE_PAGES = [
    (STUDENT, "/tableau-de-bord"),
    (STUDENT, "/mes-cours"),
    (STUDENT, "/certificats"),
    (STUDENT, "/progression"),
    (TEACHER, "/professeur/tableau-de-bord"),
    (TEACHER, "/professeur/cours/import"),
    (ADMIN, "/admin/tableau-de-bord"),
    (ADMIN, "/admin/utilisateurs"),
    (ADMIN, "/admin/utilisateurs/import"),
    (ADMIN, "/admin/cours/import"),
    (ADMIN, "/admin/lecons-qcm"),
]
# page secondaire de l'administrateur -> entrée du menu qui doit rester en surbrillance
ADMIN_SUBPAGES = [
    ("/admin/utilisateurs/import", "/admin/utilisateurs"),
    ("/admin/cours/import", "/admin/cours-groupes"),
    ("/admin/qcm/import", "/admin/lecons-qcm"),
]


def get_page(app, log_in, level, url) -> str:
    test_client = app.test_client()
    log_in(test_client, level=level)
    response = test_client.get(url)
    assert response.status_code == HTTPStatus.OK
    return response.get_data(as_text=True)


@pytest.mark.parametrize("level, url", SPACE_PAGES)
def test_every_space_page_has_the_responsive_menu(app, log_in, level, url):
    page = get_page(app, log_in, level, url)

    assert 'class="skip-link" href="#contenu-principal"' in page
    assert 'class="sidebar-toggle"' in page
    assert 'aria-controls="sidebar-panel"' in page and 'id="sidebar-panel"' in page
    assert "/static/css/ui.css" in page
    assert "/static/js/navigation.js" in page
    # une seule entrée du menu est la page courante
    assert page.count('aria-current="page"') == 1


@pytest.mark.parametrize("url, menu_url", ADMIN_SUBPAGES)
def test_admin_subpages_keep_their_menu_entry_highlighted(
    app, log_in, url, menu_url
):
    page = get_page(app, log_in, ADMIN, url)

    highlighted = re.findall(
        r'href="([^"]+)"\s+class="sidebar-link active"', page
    )
    assert highlighted == [menu_url]


def test_password_reset_page_keeps_the_users_entry_highlighted(
    app, log_in, create_user, database_file
):
    # la page du mot de passe temporaire est rendue directement par le POST :
    # sans son endpoint dans le menu, aucune entrée ne serait active
    student_id = create_user(email="reset.menu@epitech.eu", level=STUDENT)
    with closing(get_connection(database_file)) as connection:
        public_id = connection.execute(
            "SELECT public_id FROM users WHERE id = ?", (student_id,)
        ).fetchone()[0]
    test_client = app.test_client()
    log_in(test_client, level=ADMIN)
    users_page = test_client.get("/admin/utilisateurs").get_data(as_text=True)
    token = re.search(r'name="csrf_token" value="([^"]+)"', users_page)

    response = test_client.post(
        "/admin/utilisateurs/reinitialiser-mot-de-passe",
        data={"csrf_token": token.group(1), "user_public_id": public_id},
    )

    page = response.get_data(as_text=True)
    assert response.status_code == HTTPStatus.OK
    assert "Mot de passe réinitialisé" in page
    assert re.findall(
        r'href="([^"]+)"\s+class="sidebar-link active"', page
    ) == ["/admin/utilisateurs"]


def test_stacked_tables_label_each_cell_with_its_column_header():
    # sur téléphone, « table-stack » remplace l'en-tête par le data-label de
    # chaque cellule : un libellé faux ou absent mélangerait les valeurs
    stacked_tables = 0
    for template in (FRONTEND_FOLDER / "templates").rglob("*.html"):
        for table in re.findall(
            r'<table[^>]*table-stack[^>]*>.*?</table>',
            template.read_text(),
            re.DOTALL,
        ):
            headers = re.findall(r"<th>\s*(.*?)\s*</th>", table, re.DOTALL)
            first_row = re.search(r"<tbody>.*?</tr>", table, re.DOTALL).group(0)
            cells = re.findall(r"<td\b([^>]*)>", first_row)
            labels = [
                re.search(r'data-label="([^"]+)"', attributes)
                for attributes in cells
            ]
            assert all(labels), template.name
            assert [label.group(1) for label in labels] == headers, template.name
            stacked_tables += 1
    assert stacked_tables == 5


def test_navigation_script_marks_the_target_of_the_skip_link():
    base_template = (FRONTEND_FOLDER / "templates" / "base.html").read_text()
    navigation_script = (
        FRONTEND_FOLDER / "static" / "js" / "navigation.js"
    ).read_text()

    assert 'href="#contenu-principal"' in base_template
    assert 'MAIN_CONTENT_ID = "contenu-principal"' in navigation_script


def test_dark_mode_script_and_its_site_copy_share_the_stored_theme():
    # theme.js reprend le script en ligne de base.html pour les pages dont la
    # CSP interdit les scripts en ligne : les deux doivent lire la même clé
    base_template = (FRONTEND_FOLDER / "templates" / "base.html").read_text()
    theme_script = (FRONTEND_FOLDER / "static" / "js" / "theme.js").read_text()

    assert 'localStorage.getItem("epidev-theme")' in base_template
    assert 'localStorage.getItem("epidev-theme")' in theme_script
    assert "dashboard-dark" in base_template and "dashboard-dark" in theme_script


def test_dark_mode_scripts_follow_the_system_preference_without_a_saved_choice():
    for script in (
        FRONTEND_FOLDER / "templates" / "base.html",
        FRONTEND_FOLDER / "static" / "js" / "theme.js",
    ):
        source = script.read_text()
        assert "(prefers-color-scheme: dark)" in source, script.name
        assert "savedTheme === null" in source, script.name


def test_connected_layouts_apply_the_theme_before_the_content_is_displayed():
    # appliqué à la fin du <body>, le thème laissait voir une page claire avant de passer au sombre
    templates = FRONTEND_FOLDER / "templates"
    base_template = (templates / "base.html").read_text()

    assert "{% block theme_early %}{% if early_theme %}" in base_template
    assert base_template.index("theme_early") < base_template.index('class="skip-link"')
    for layout in ("student", "teacher", "admin"):
        assert "{% set early_theme = true %}" in (templates / "layouts" / f"{layout}.html").read_text(), layout
    # les pages dont la CSP interdit tout script en ligne n'ont pas ce script
    for template in ("admin/apercu_cours.html", "admin/modifier_lecon.html"):
        assert "{% block theme_early %}{% endblock %}" in (templates / template).read_text(), template


def test_base_template_has_a_description_and_a_light_favicon():
    base_template = (FRONTEND_FOLDER / "templates" / "base.html").read_text()
    images = FRONTEND_FOLDER / "static" / "img"

    assert '<meta name="description"' in base_template
    assert "img/favicon.png" in base_template
    # le logo de l'interface et le favicon sont chargés sur chaque page : quelques dizaines de Ko au plus
    assert (images / "favicon.png").stat().st_size < 20_000
    assert (images / "logo4.png").stat().st_size < 100_000


def test_templates_have_no_inline_event_handler():
    # un gestionnaire en ligne (onclick, onsubmit…) est bloqué par une CSP
    # stricte : les confirmations passent par `data-confirm`
    handler = re.compile(
        r"<[^>]*\son(?:click|change|submit|input|load|focus|blur)\s*=",
        re.IGNORECASE,
    )

    offenders = [
        str(template.relative_to(FRONTEND_FOLDER))
        for template in (FRONTEND_FOLDER / "templates").rglob("*.html")
        if handler.search(template.read_text())
    ]

    assert offenders == []


def test_group_deletion_confirmation_repeats_the_server_rule():
    # le lot 1 refuse la suppression d'un groupe qui compte des élèves : la
    # confirmation annonce cette règle, le serveur reste seul juge
    template = (
        FRONTEND_FOLDER / "templates" / "admin" / "gestion_cours.html"
    ).read_text()

    confirmations = re.findall(r'data-confirm="([^"]+)"', template)
    [deletion] = [
        text for text in confirmations if text.startswith("Supprimer le groupe")
    ]
    assert "Seul un groupe sans élève peut être supprimé" in deletion
    assert "group['name']" in deletion
    assert "perdront l'accès" not in deletion


@pytest.mark.parametrize(
    "template_name, endpoint",
    [
        ("admin/utilisateurs.html", "admin_reset_user_password"),
        ("admin/ticket_detail.html", "admin_restore_ticket"),
    ],
)
def test_destructive_forms_of_lot_2_confirm_without_losing_csrf(
    template_name, endpoint
):
    template = (FRONTEND_FOLDER / "templates" / template_name).read_text()

    form = re.search(rf"<form[^>]*{endpoint}.*?</form>", template, re.DOTALL)
    assert form is not None
    assert "data-confirm=" in form.group(0)
    assert 'name="csrf_token"' in form.group(0)


def test_publication_asks_for_confirmation_before_notifying_students():
    template = (
        FRONTEND_FOLDER / "templates" / "admin" / "gestion_cours.html"
    ).read_text()

    assert "seront notifiés" in template
    assert "Dépublier «" in template


def test_menu_icons_are_decorative():
    icons = (FRONTEND_FOLDER / "templates" / "components" / "icons.html").read_text()

    assert 'aria-hidden="true"' in icons
    assert 'focusable="false"' in icons


LUCIDE_FOLDER = FRONTEND_FOLDER / "static" / "vendor" / "lucide" / "1.93.0"
ICONS_TEMPLATE = FRONTEND_FOLDER / "templates" / "components" / "icons.html"
# flèches, symboles, dingbats, formes géométriques et emojis : une icône passe par icon(), jamais par un caractère
GLYPH_ICON_PATTERN = re.compile(
    "[\u2190-\u21ff\u2600-\u27bf\u25a0-\u25ff\u2b00-\u2bff\U0001f300-\U0001faff]"
)


def defined_icon_names() -> set[str]:
    return set(re.findall(r'name == "([a-z-]+)"', ICONS_TEMPLATE.read_text()))


def test_lucide_is_identified_by_version_and_license_without_script_font_or_cdn():
    template = ICONS_TEMPLATE.read_text()
    license_text = (LUCIDE_FOLDER / "LICENSE.txt").read_text()

    assert "Lucide 1.93.0" in template and "lucide-static" in template
    assert license_text.startswith("ISC License") and "Lucide Icons and Contributors" in license_text
    # tracés copiés dans le gabarit : aucun fichier chargé, donc ni script, ni police, ni feuille de style
    assert [path.name for path in LUCIDE_FOLDER.iterdir()] == ["LICENSE.txt"]
    assert [path.name for path in LUCIDE_FOLDER.parent.iterdir()] == ["1.93.0"]
    assert "style=" not in template and "<script" not in template and "<link" not in template


def test_icon_macro_renders_a_decorative_svg_whose_size_can_be_set(app):
    icons = app.jinja_env.get_template("components/icons.html").module

    default_icon = str(icons.icon("arrow-right"))
    small_icon = str(icons.icon("star", 14))

    for svg in (default_icon, small_icon):
        assert svg.startswith("<svg") and svg.endswith("</svg>")
        assert 'aria-hidden="true"' in svg and 'focusable="false"' in svg
        assert 'stroke="currentColor"' in svg and "style=" not in svg
    assert 'class="icon icon-arrow-right"' in default_icon and 'width="20"' in default_icon
    assert 'width="14"' in small_icon and 'height="14"' in small_icon


def test_every_icon_name_used_by_templates_and_routes_is_drawn_by_the_macro():
    drawn = defined_icon_names()
    used = set()
    for template in (FRONTEND_FOLDER / "templates").rglob("*.html"):
        used |= set(re.findall(r'icon\("([a-z-]+)"', template.read_text()))
    backend_folder = FRONTEND_FOLDER.parent / "backend"
    for module in (backend_folder / "routes" / "student.py", backend_folder / "demo_data.py"):
        source = module.read_text()
        used |= set(re.findall(r'"icone": "([a-z-]+)"', source))
        used |= set(re.findall(r'icon = "([a-z-]+)"', source))

    assert {"arrow-right", "arrow-left", "download", "star", "code", "circle-check", "play", "checklist"} <= used
    assert used <= drawn, sorted(used - drawn)


DATE_FIELD = re.compile(
    r"\{\{\s*([\w.\[\]\"']*(?:_at|date)[\"'\]]*)\s*(\|[^}]*)?\}\}"
)


def test_every_date_read_from_the_database_goes_through_a_paris_filter():
    # une date brute s'afficherait en UTC (« 2026-12-16 13:25:20 ») alors que
    # les pages de l'administrateur affichent l'heure de Paris
    raw_dates = []
    for template in (FRONTEND_FOLDER / "templates").rglob("*.html"):
        for field, filters in DATE_FIELD.findall(template.read_text()):
            if "paris_date" not in filters:
                raw_dates.append(f"{template.name}: {field}")

    assert raw_dates == []


def test_no_text_glyph_or_emoji_stands_in_for_an_icon_in_pages_scripts_and_styles():
    sources = [
        *(FRONTEND_FOLDER / "templates").rglob("*.html"),
        *(FRONTEND_FOLDER / "static" / "js").glob("*.js"),
        *(FRONTEND_FOLDER / "static" / "css").glob("*.css"),
        FRONTEND_FOLDER.parent / "backend" / "routes" / "student.py",
        FRONTEND_FOLDER.parent / "backend" / "demo_data.py",
    ]

    offenders = {
        source.name: sorted(set(GLYPH_ICON_PATTERN.findall(source.read_text())))
        for source in sources
        if GLYPH_ICON_PATTERN.search(source.read_text())
    }

    assert offenders == {}


@pytest.mark.parametrize(("level", "url"), SPACE_PAGES)
def test_rendered_space_pages_draw_svg_icons_and_no_glyph_character(app, log_in, level, url):
    page = get_page(app, log_in, level, url)

    assert 'class="icon icon-' in page
    assert GLYPH_ICON_PATTERN.findall(page) == []


def test_login_page_draws_the_submit_arrow_as_an_svg_icon(app):
    page = app.test_client().get("/login").get_data(as_text=True)

    assert 'class="icon icon-arrow-right"' in page
    assert GLYPH_ICON_PATTERN.findall(page) == []


STUDENT_TEMPLATES = [
    "tableau_de_bord.html",
    "mes_cours.html",
    "cours.html",
    "lecon.html",
    "qcm.html",
    "qcm_question.html",
    "qcm_resultat.html",
    "qcm_terminer.html",
    "certificats.html",
    "assistance.html",
    "ticket_detail.html",
    "notifications.html",
    "progression.html",
]


BASECOAT_FOLDER = FRONTEND_FOLDER / "static" / "vendor" / "basecoat" / "1.4.6"
# Empreinte du fichier publié sur npm (basecoat-css 1.4.6) : une copie modifiée ou d'une autre version la change
BASECOAT_CSS_SHA256 = "4f9564428a1555419a247fd73239f80da580f6ad33cb4976a3e7ea9f67f246af"


def stylesheets_of(page: str) -> list[str]:
    # ui-nojs.css n'est chargée que sans JavaScript (<noscript>) : elle ne compte pas dans l'ordre
    names = re.findall(
        r'href="/static/(?:css|vendor/basecoat/[0-9.]+)/([a-z_.-]+\.css)"', page
    )
    return [name for name in names if name != "ui-nojs.css"]


@pytest.mark.parametrize("url", ["/tableau-de-bord", "/mes-cours", "/certificats", "/progression"])
def test_student_pages_load_basecoat_before_the_theme_that_overrides_its_tokens(
    app, log_in, url
):
    page = get_page(app, log_in, STUDENT, url)

    assert stylesheets_of(page) == [
        "login.css",
        "workspace.css",
        "student.css",
        "ui.css",
        "basecoat.cdn.min.css",
        "components.css",
        "theme.css",
        "shell.css",
    ]


# page publique -> feuille de style propre à son gabarit
PUBLIC_PAGES = [
    ("/login", "auth.css"),
    ("/mot-de-passe-oublie", "auth.css"),
    ("/inscription", "auth.css"),
    ("/informations/aide", "public.css"),
    ("/adresse-inconnue", "public.css"),
]


@pytest.mark.parametrize("url, page_stylesheet", PUBLIC_PAGES)
def test_public_pages_load_basecoat_then_their_own_stylesheet(app, url, page_stylesheet):
    page = app.test_client().get(url).get_data(as_text=True)

    assert stylesheets_of(page) == [
        "login.css",
        "ui.css",
        "basecoat.cdn.min.css",
        "components.css",
        page_stylesheet,
        "theme.css",
        "shell.css",
    ]


TEACHER_TEMPLATES = [
    "dashboard.html",
    "students.html",
    "groups.html",
    "courses.html",
    "results.html",
    "assistance.html",
]


@pytest.mark.parametrize(
    "url",
    [
        "/professeur/tableau-de-bord",
        "/professeur/etudiants",
        "/professeur/groupes",
        "/professeur/cours",
        "/professeur/resultats",
        "/professeur/assistance",
    ],
)
def test_teacher_pages_load_basecoat_and_their_stylesheets(app, log_in, url):
    page = get_page(app, log_in, TEACHER, url)

    assert stylesheets_of(page) == [
        "login.css",
        "workspace.css",
        "teacher.css",
        "ui.css",
        "basecoat.cdn.min.css",
        "components.css",
        "theme.css",
        "shell.css",
    ]


@pytest.mark.parametrize("template_name", TEACHER_TEMPLATES)
def test_teacher_templates_use_the_shared_layout_without_inline_style(template_name):
    template = (FRONTEND_FOLDER / "templates" / "teacher" / template_name).read_text()

    assert '{% extends "layouts/teacher.html" %}' in template
    assert "style=" not in template
    assert "<link" not in template


ADMIN_TEMPLATES = [
    "dashboard.html",
    "tickets.html",
    "ticket_detail.html",
    "utilisateurs.html",
    "mot_de_passe_reinitialise.html",
    "gestion_cours.html",
    "import_cours.html",
    "import_qcm.html",
    "import_utilisateurs.html",
    "lecons_qcm.html",
    "notes_resultats.html",
    "modifier_lecon.html",
    "apercu_cours.html",
    "apercu_qcm.html",
]


@pytest.mark.parametrize(
    "url",
    [
        "/admin/tableau-de-bord",
        "/admin/utilisateurs",
        "/admin/utilisateurs/import",
        "/admin/cours-groupes",
        "/admin/cours/import",
        "/admin/lecons-qcm",
        "/admin/qcm/import",
        "/admin/notes-resultats",
        "/admin/tickets",
    ],
)
def test_admin_pages_load_basecoat_and_their_stylesheets(app, log_in, url):
    page = get_page(app, log_in, ADMIN, url)

    assert stylesheets_of(page) == [
        "login.css",
        "workspace.css",
        "admin.css",
        "ui.css",
        "basecoat.cdn.min.css",
        "components.css",
        "theme.css",
        "shell.css",
    ]


@pytest.mark.parametrize("template_name", ADMIN_TEMPLATES)
def test_admin_templates_use_the_shared_layout_without_inline_style(template_name):
    # les aperçus et la modification d'une leçon ont une CSP sans style en ligne
    template = (FRONTEND_FOLDER / "templates" / "admin" / template_name).read_text()

    assert re.search(r'\{% extends "layouts/(admin|teacher)\.html"', template)
    assert "style=" not in template
    assert "<link" not in template
    # un script externe est permis (theme.js des pages à CSP stricte) ; jamais un script en ligne
    assert not re.search(r"<script(?![^>]*\bsrc=)", template)


LEGACY_STYLESHEETS = [
    "tableau_de_bord.css", "admin_dashboard.css", "course_import.css", "import_users.css", "lecons_qcm.css",
    "notes_resultats.css", "tickets.css", "assistance.css", "teacher_courses.css", "teacher_groups.css",
    "teacher_results.css", "teacher_students.css", "shadcn.css",
]


@pytest.mark.parametrize("stylesheet", LEGACY_STYLESHEETS)
def test_replaced_stylesheets_are_gone_and_no_longer_cited(stylesheet):
    # chaque espace est migré : une ancienne feuille réapparue ou encore citée reprendrait la main sur Basecoat
    assert not (FRONTEND_FOLDER / "static" / "css" / stylesheet).exists()
    for template in (FRONTEND_FOLDER / "templates").rglob("*.html"):
        assert stylesheet not in template.read_text(), template.name


def test_basecoat_is_copied_unmodified_with_its_license():
    css = (BASECOAT_FOLDER / "basecoat.cdn.min.css").read_bytes()
    license_text = (BASECOAT_FOLDER / "LICENSE.txt").read_text()

    assert hashlib.sha256(css).hexdigest() == BASECOAT_CSS_SHA256
    assert css.startswith(b"/*! tailwindcss v4")
    assert "MIT License" in license_text and "Ronan Berder" in license_text
    # aucune autre version ni script chargé par défaut : le CSS seul suffit aux composants utilisés
    assert [path.name for path in BASECOAT_FOLDER.parent.iterdir()] == ["1.4.6"]
    assert not list(BASECOAT_FOLDER.glob("*.js"))


def test_base_template_loads_the_pinned_basecoat_version_for_every_page():
    base = (FRONTEND_FOLDER / "templates" / "base.html").read_text()

    assert "vendor/basecoat/1.4.6/basecoat.cdn.min.css" in base
    assert base.index("basecoat.cdn.min.css") < base.index("css/components.css")
    assert "cdn.jsdelivr" not in base and "http://" not in base and "https://" not in base
    for layout in (FRONTEND_FOLDER / "templates" / "layouts").glob("*.html"):
        assert "basecoat" not in layout.read_text().lower(), layout.name


def test_global_resets_sit_in_the_base_layer_so_that_basecoat_components_keep_their_padding():
    # le CSS d'EpiDev n'est dans aucune couche et l'emporte sur Basecoat : un « * { padding: 0 } » ou un
    # « a { color: inherit } » hors couche viderait le remplissage des boutons et la couleur de leur texte
    css = (FRONTEND_FOLDER / "static" / "css" / "login.css").read_text()

    assert css.index("@layer properties, theme, base, components, utilities;") < css.index(":root {")
    reset = re.search(r"@layer base \{(.*?)\n\}", css, re.DOTALL)
    assert reset is not None
    assert "padding: 0;" in reset.group(1) and "color: inherit;" in reset.group(1)
    outside_layer = css.replace(reset.group(0), "")
    assert not re.search(r"(?m)^\*\s*\{", outside_layer)
    assert not re.search(r"(?m)^a\s*\{", outside_layer)


@pytest.mark.parametrize("template_name", STUDENT_TEMPLATES)
def test_student_templates_use_the_shared_layout_without_inline_style(template_name):
    # la page d'une leçon interdit les styles en ligne (CSP) : une barre de
    # progression est un <progress>, jamais un style="width: …"
    template = (FRONTEND_FOLDER / "templates" / template_name).read_text()

    assert '{% extends "layouts/student.html" %}' in template
    assert "style=" not in template
    assert "<link" not in template


def test_student_layout_wraps_the_page_in_a_main_landmark():
    layout = (FRONTEND_FOLDER / "templates" / "layouts" / "student.html").read_text()

    assert '<main class="dashboard-content">' in layout
    assert "components/sidebar.html" in layout
    assert "css/student.css" in layout
    assert "style=" not in layout


def test_quiz_card_clips_without_becoming_the_scroll_container_of_the_sticky_bar():
    # la carte de Basecoat est en « overflow: hidden » : conteneur de défilement de la barre Précédent / Suivant,
    # elle l'empêcherait de rester en bas de l'écran sur mobile (position: sticky ne se fixe que dans le défilement
    # de la page) ; « overflow: clip » garde les coins arrondis sans créer ce conteneur
    css = (FRONTEND_FOLDER / "static" / "css" / "student.css").read_text()
    template = (FRONTEND_FOLDER / "templates" / "qcm_question.html").read_text()
    mobile_rules = css[css.index("html:has(.quiz-navigation)"):]

    assert re.search(r"\.quiz-card\s*\{[^}]*overflow:\s*clip;", mobile_rules)
    assert re.search(r"\.quiz-navigation\s*\{[^}]*position:\s*sticky;", mobile_rules)
    assert 'class="card quiz-card"' in template
    assert "js/qcm.js" in template


def test_touch_target_height_is_not_forced_on_radios_and_checkboxes():
    # une hauteur minimale de 44 px sur un <input class="input"> radio ou case à cocher en ferait une pastille ;
    # leur étiquette (au moins 48 px pour un choix de QCM) sert de cible tactile
    css = (FRONTEND_FOLDER / "static" / "css" / "components.css").read_text()
    touch_rule = re.search(r"@media \(max-width: 1024px\), \(pointer: coarse\) \{(.*?)\n\}", css, re.DOTALL).group(1)

    assert '.input:not([type="radio"], [type="checkbox"])' in touch_rule
    assert not re.search(r"(?m)^\s*\.input,", touch_rule)


@pytest.mark.parametrize(
    "stylesheet",
    [
        "workspace.css", "student.css", "teacher.css", "admin.css", "shell.css", "components.css", "auth.css", "public.css",
        "login.css", "ui.css",
    ],
)
def test_epidev_stylesheets_use_theme_variables_for_colors(stylesheet):
    # les couleurs sont définies une seule fois, dans les variables de thème (theme.css)
    css = (FRONTEND_FOLDER / "static" / "css" / stylesheet).read_text()
    outside_variables = re.sub(r"(?m)^\s*--[a-z-]+:.*$", "", re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL))

    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|\b(?:hsl|rgb)a?\(", outside_variables)


def test_theme_overrides_basecoat_tokens_in_both_modes_with_a_sans_serif_font():
    css = (FRONTEND_FOLDER / "static" / "css" / "theme.css").read_text()

    assert "--primary:" in css and "--sidebar:" in css
    # Basecoat lit la classe « dark » de <html> ; body.dashboard-dark sert encore aux feuilles héritées
    assert ".dark,\nbody.dashboard-dark {" in css
    assert "html.dark {\n    color-scheme: dark;" in css
    assert "--font-sans: ui-sans-serif" in css
    assert "Georgia" not in css


def test_theme_script_and_its_site_copy_set_dark_on_html_and_on_body():
    for script in (
        FRONTEND_FOLDER / "templates" / "base.html",
        FRONTEND_FOLDER / "static" / "js" / "theme.js",
    ):
        source = script.read_text()
        assert 'document.documentElement.classList.toggle("dark", isDark)' in source, script.name
        assert 'document.body.classList.toggle("dashboard-dark", isDark)' in source, script.name


def test_public_pages_drop_the_dark_class_of_html_too():
    navigation = (FRONTEND_FOLDER / "static" / "js" / "navigation.js").read_text()

    assert 'document.documentElement.classList.remove("dark")' in navigation


def test_dialog_restores_the_native_centering_removed_by_the_global_reset():
    css = (FRONTEND_FOLDER / "static" / "css" / "components.css").read_text()
    dialog_rule = re.search(r"(?m)^\.dialog \{(.*?)^\}", css, re.DOTALL)

    assert dialog_rule is not None
    assert "margin: auto;" in dialog_rule.group(1)


def test_dialogs_open_through_data_attributes_not_inline_handlers():
    navigation = (FRONTEND_FOLDER / "static" / "js" / "navigation.js").read_text()
    certificates = (FRONTEND_FOLDER / "templates" / "certificats.html").read_text()
    macros = (FRONTEND_FOLDER / "templates" / "components" / "ui.html").read_text()

    assert 'data-dialog-open="certificate-dialog"' in certificates
    assert "data-dialog-open" in navigation and "data-dialog-close" in macros
    assert not re.search(r"\son(?:click|pointerdown)\s*=", certificates + macros)


def test_pending_submit_disables_every_button_but_labels_only_the_one_clicked():
    # un double clic sur « Suivant » / « Terminer » d'un même formulaire (qcm_question.html) ne doit pas
    # envoyer deux fois : tous les boutons d'envoi sont désactivés, seul celui réellement cliqué (event.submitter)
    # annonce l'attente, et un retour arrière depuis le cache du navigateur (bfcache) les réactive.
    navigation = (FRONTEND_FOLDER / "static" / "js" / "navigation.js").read_text()

    assert "form.dataset && form.dataset.pendingLabel" in navigation
    assert "event.submitter" in navigation
    assert 'form.querySelectorAll("button[type=\'submit\']")' in navigation
    assert 'clicked.setAttribute("aria-busy", "true")' in navigation
    assert "event.persisted" in navigation and "button.disabled = false" in navigation


@pytest.mark.parametrize(
    ("template_name", "action_endpoint"),
    [
        ("lecon.html", "submit_lesson_completion"),
        ("qcm_terminer.html", "submit_qcm_attempt"),
        ("assistance.html", "submit_support_ticket"),
        (Path("teacher") / "assistance.html", "submit_teacher_support_ticket"),
    ],
)
def test_consequential_single_submit_forms_opt_into_the_pending_state(
    template_name, action_endpoint
):
    # ces quatre envois ne peuvent pas être répétés sans risque (correction d'une tentative, ticket dupliqué,
    # validation d'une leçon) et n'ont qu'un bouton d'envoi : ils doivent porter data-pending-label.
    template = (FRONTEND_FOLDER / "templates" / template_name).read_text()
    form = re.search(
        r"<form\b[^>]*" + re.escape(action_endpoint) + r".*?</form>",
        template,
        re.DOTALL,
    )

    assert form is not None, template_name
    assert "data-pending-label=" in form.group(0), template_name


def test_ui_macros_render_basecoat_components(app):
    ui = app.jinja_env.get_template("components/ui.html").module

    assert ui.badge("Validée", "success") == (
        '<span class="badge" data-variant="success">Validée</span>'
    )
    assert ui.badge("Neuf", "default") == '<span class="badge">Neuf</span>'
    progress = ui.progress(40, "Progression du cours")
    assert 'class="progress"' in progress and 'value="40"' in progress
    assert 'aria-label="Progression du cours"' in progress
    assert "style=" not in progress
    trail = ui.breadcrumbs([("Mes cours", "/mes-cours"), ("Python", None)])
    assert '<nav class="breadcrumb" aria-label="Fil d\'Ariane">' in trail
    assert '<a href="/mes-cours">Mes cours</a>' in trail
    assert '<span class="breadcrumb-current">Python</span>' in trail
    # le menu porte déjà aria-current : le fil d'Ariane ne le répète pas
    assert "aria-current" not in trail


def test_password_field_macro_renders_an_accessible_toggle_without_inline_handler(app):
    ui = app.jinja_env.get_template("components/ui.html").module

    field = str(ui.password_field(
        "new_password", "new_password", "Nouveau mot de passe", "Choisissez", "new-password",
        min_length=10, max_length=128, autofocus=True,
    ))

    assert 'type="password"' in field and 'autocomplete="new-password"' in field
    assert 'minlength="10"' in field and 'maxlength="128"' in field and "autofocus" in field
    assert 'data-password-toggle="new_password"' in field
    assert 'aria-label="Afficher le mot de passe"' in field and 'aria-pressed="false"' in field
    assert 'data-hide-label="Masquer le mot de passe"' in field
    assert not re.search(r"\son[a-z]+\s*=", field)
    script = (FRONTEND_FOLDER / "static" / "js" / "password-toggle.js").read_text()
    assert "[data-password-toggle]" in script


def test_access_pages_use_the_shared_layout_and_the_password_macro_without_inline_script():
    templates = FRONTEND_FOLDER / "templates"

    for name in ("login.html", "mot_de_passe.html", "premier_mot_de_passe.html", "inscription.html"):
        template = (templates / name).read_text()
        assert '{% extends "layouts/auth.html" %}' in template, name
        assert "<script" not in template and "<link" not in template and "style=" not in template, name
    assert "password_field(" in (templates / "login.html").read_text()
    assert "password_field(" in (templates / "premier_mot_de_passe.html").read_text()


def test_ui_macros_escape_their_text(app):
    ui = app.jinja_env.get_template("components/ui.html").module

    assert "<script>" not in ui.badge("<script>x</script>")
    assert "&lt;script&gt;" in ui.badge("<script>x</script>")
    assert "<script>" not in ui.breadcrumbs([("<b>x</b>", None)])
    assert "<script>" not in ui.empty_state("<script>x</script>")
    assert "<script>" not in ui.avatar("<b>", "<script>x</script>")


# ACCESSIBILITÉ : focus, contrastes, cibles tactiles, QCM sur mobile
CSS_FOLDER = FRONTEND_FOLDER / "static" / "css"


def read_css(name: str) -> str:
    return (CSS_FOLDER / name).read_text()


def theme_tokens(block_start: str) -> dict[str, tuple[float, float, float]]:
    # jetons « hsl(h s% l%) » du bloc de theme.css qui commence par block_start, en RVB sur 0-255
    css = read_css("theme.css")
    block = css[css.index(block_start):]
    block = block[: block.index("\n}")]
    tokens = {}
    for name, hue, saturation, lightness in re.findall(r"(--[a-z-]+):\s*hsl\((\d+) (\d+)% (\d+)%\)", block):
        red, green, blue = colorsys.hls_to_rgb(int(hue) / 360, int(lightness) / 100, int(saturation) / 100)
        tokens[name] = (red * 255, green * 255, blue * 255)
    return tokens


def luminance(color: tuple[float, float, float]) -> float:
    def channel(value: float) -> float:
        value /= 255
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4

    red, green, blue = (channel(value) for value in color)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(first: tuple[float, float, float], second: tuple[float, float, float]) -> float:
    lighter, darker = sorted((luminance(first), luminance(second)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def mix(first: tuple[float, float, float], second: tuple[float, float, float], first_share: float) -> tuple[float, ...]:
    # color-mix(in srgb, first <part> %, second)
    return tuple(a * first_share + b * (1 - first_share) for a, b in zip(first, second))


def hex_color(css_hex: str) -> tuple[float, float, float]:
    return tuple(float(int(css_hex[index:index + 2], 16)) for index in (1, 3, 5))


def mode_tokens() -> dict[str, dict[str, tuple[float, float, float]]]:
    light, dark = theme_tokens(":root {"), theme_tokens(".dark,\nbody.dashboard-dark {")
    dark_focus = re.search(r"body\.dashboard-dark \{[^}]*--ui-focus:\s*(#[0-9a-fA-F]{6})", read_css("ui.css"))
    assert dark_focus is not None
    # le thème clair lit --ui-focus dans --ring (theme.css), le sombre dans ui.css
    light["--ui-focus"] = light["--ring"]
    dark["--ui-focus"] = hex_color(dark_focus.group(1))
    return {"clair": light, "sombre": dark}


@pytest.mark.parametrize("mode", ["clair", "sombre"])
def test_focus_color_has_3_to_1_against_the_surfaces_it_is_drawn_on(mode):
    tokens = mode_tokens()[mode]

    for surface in ("--background", "--card", "--muted"):
        assert contrast(tokens["--ui-focus"], tokens[surface]) >= 3, (mode, surface)
    # la carte de reprise a le fond de la couleur du contour : son contour prend la couleur du texte qu'elle porte
    assert contrast(tokens["--primary-foreground"], tokens["--primary"]) >= 3
    assert re.search(r"\.card\.card-primary \{[^}]*--ui-focus:\s*var\(--primary-foreground\);", read_css("components.css"))


def test_continue_card_action_outweighs_a_plain_secondary_button():
    # Un bouton secondaire ordinaire (gris pâle, components.css n'y touche pas) se voyait à peine sur la carte
    # de reprise, pourtant l'action la plus utile de la page : .continue-cta lui donne un fond plein et du gras,
    # avec les mêmes jetons --primary / --primary-foreground dont le contraste est déjà vérifié ci-dessus.
    components = read_css("components.css")
    dashboard = (FRONTEND_FOLDER / "templates" / "tableau_de_bord.html").read_text()
    rule = re.search(r"(?m)^\.continue-cta \{(.*?)^\}", components, re.DOTALL)

    assert rule is not None
    assert "background: var(--primary-foreground);" in rule.group(1)
    assert "color: var(--primary);" in rule.group(1)
    assert "font-weight: 700;" in rule.group(1)
    assert dashboard.count('class="btn continue-cta" data-variant="secondary"') == 2


def test_focus_outline_is_solid_and_never_starts_from_basecoats_translucent_ring():
    # Basecoat dessine un halo à 50 % de transparence (2,14:1 sur blanc) et anime la couleur du contour depuis lui
    css = read_css("ui.css")
    rule = re.search(r"a:focus-visible,\n.*?\[tabindex\]:focus-visible \{(.*?)\n\}", css, re.DOTALL)

    assert rule is not None
    assert "outline: 3px solid var(--ui-focus) !important;" in rule.group(1)
    assert "--tw-ring-color: transparent;" in rule.group(1)
    transitions = re.search(r"transition-property:\s*([^;]*);", rule.group(1))
    assert transitions is not None and "outline" not in transitions.group(1) and "all" not in transitions.group(1)


def test_focus_of_a_field_with_a_button_is_drawn_around_the_whole_group_in_a_solid_color():
    # le groupe (mot de passe + « Afficher », recherche) a un halo de Basecoat à 50 % quand sa saisie a le focus
    css = read_css("components.css")

    group = re.search(r"\.input-group:has\(> input:focus-visible\) \{(.*?)\n\}", css, re.DOTALL)
    assert group is not None and "outline: 3px solid var(--ui-focus);" in group.group(1)
    assert re.search(r"\.input-group:focus-within \{[^}]*--tw-ring-color:\s*transparent;", css)
    assert re.search(r"\.input-group > input:focus-visible \{[^}]*outline:\s*none !important;", css)


@pytest.mark.parametrize("mode", ["clair", "sombre"])
def test_certificate_thumbnail_texts_have_4_5_to_1_in_both_modes(mode):
    tokens = mode_tokens()[mode]
    student = read_css("student.css")
    logo = re.search(r"\.certificate-logo \{[^}]*color:\s*color-mix\(in srgb, var\(--primary\) (\d+)%, var\(--foreground\)\)", student)

    assert logo is not None
    logo_color = mix(tokens["--primary"], tokens["--foreground"], int(logo.group(1)) / 100)
    assert contrast(logo_color, tokens["--muted"]) >= 4.5
    assert re.search(r"\.certificate-certified \{[^}]*color:\s*var\(--muted-foreground\);", student)
    assert contrast(tokens["--muted-foreground"], tokens["--muted"]) >= 4.5


@pytest.mark.parametrize("mode", ["clair", "sombre"])
def test_next_step_flag_text_has_4_5_to_1_on_its_tinted_background(mode):
    # le seul --primary sur ce fond teinté ne faisait que 4,2:1 en clair (texte de 11 px) : le texte est
    # mélangé à --foreground ; les parts sont lues dans la feuille, pas recopiées ici
    tokens = mode_tokens()[mode]
    rule = re.search(r"\.course-step-next-flag \{(.*?)\n\}", read_css("workspace.css"), re.DOTALL)
    assert rule is not None
    background = re.search(r"background:\s*color-mix\(in srgb, var\(--primary\) (\d+)%, var\(--card\)\)", rule.group(1))
    text = re.search(r"color:\s*color-mix\(in srgb, var\(--primary\) (\d+)%, var\(--foreground\)\)", rule.group(1))
    assert background is not None and text is not None

    fill = mix(tokens["--primary"], tokens["--card"], int(background.group(1)) / 100)
    ink = mix(tokens["--primary"], tokens["--foreground"], int(text.group(1)) / 100)

    assert contrast(ink, fill) >= 4.5, mode


@pytest.mark.parametrize("mode", ["clair", "sombre"])
def test_active_ticket_filter_counter_has_4_5_to_1_with_the_inverted_tokens(mode):
    # sur le bouton plein du filtre actif, la pastille 18 % du texte ne faisait que 3,8:1 en clair
    tokens = mode_tokens()[mode]
    rule = re.search(r"\.ticket-filters \.btn\[aria-current\] \.ticket-count \{(.*?)\n\}", read_css("admin.css"), re.DOTALL)
    assert rule is not None
    assert re.search(r"background:\s*var\(--primary-foreground\);", rule.group(1))
    assert re.search(r"color:\s*var\(--primary\);", rule.group(1))

    assert contrast(tokens["--primary"], tokens["--primary-foreground"]) >= 4.5, mode

def test_legacy_fixed_colors_no_longer_override_the_thumbnail_texts():
    # ui.css, chargé après student.css, posait un bleu et un gris clairs fixes, illisibles sur le fond sombre
    ui = read_css("ui.css")
    fixed_color_rules = re.findall(r":is\(([^)]*)\)\s*\{\s*color:\s*var\(--palette-[a-z-]+\);", ui)

    assert fixed_color_rules
    assert not any(".certificate-logo" in rule or ".certificate-certified" in rule for rule in fixed_color_rules)


def test_touch_targets_of_the_commands_are_44_pixels_high():
    components, shell, ui = read_css("components.css"), read_css("shell.css"), read_css("ui.css")
    sidebar_link = re.search(r"(?m)^\.sidebar-link \{(.*?)^\}", shell, re.DOTALL)
    ticket_link = re.search(r"\.ticket-row a\.ticket-subject \{(.*?)\n\}", ui, re.DOTALL)

    assert sidebar_link is not None and "min-height: 2.75rem;" in sidebar_link.group(1)
    assert ticket_link is not None and "min-height: var(--ui-tap-size);" in ticket_link.group(1)
    assert "--ui-tap-size: 44px;" in ui
    assert re.search(r"\.input-group \[data-password-toggle\] \{[^}]*min-height: 2\.75rem;[^}]*min-width: 2\.75rem;", components)
    assert re.search(r"\.input-group:has\(\[data-password-toggle\]\) \{[^}]*height: auto;[^}]*min-height: 2\.75rem;", components)
    assert re.search(r"\.link-action \{[^}]*min-height: 2\.75rem;", components)
    # « data-size="sm" » (puces de filtre, petits boutons) imposait 32 px et l'emportait sur la règle tactile
    assert re.search(r'@media \(max-width: 1024px\), \(pointer: coarse\) \{\s*\.btn,\s*\.btn\[data-size="sm"\],', components)
    for template in ("admin/ticket_detail.html", "admin/dashboard.html", "teacher/dashboard.html"):
        assert 'class="link link-action"' in (FRONTEND_FOLDER / "templates" / template).read_text(), template


def test_active_sidebar_link_is_visually_distinct_from_a_mere_hover():
    # La page courante et un simple survol posaient le même fond (--sidebar-accent) : rien ne les distinguait
    # après le passage de la souris. Seule la page courante porte désormais le liseré et l'icône de marque.
    shell = read_css("shell.css")
    hover_rule = re.search(
        r"\.sidebar-link:hover,\s*\.sidebar-link:focus-visible \{(.*?)\n\}", shell, re.DOTALL
    )
    active_rule = re.search(
        r"(?m)^\.sidebar-link\.active \{(.*?)^\}", shell, re.DOTALL
    )

    assert hover_rule is not None and active_rule is not None
    assert "box-shadow" not in hover_rule.group(1)
    assert "box-shadow: inset 0.1875rem 0 0 0 var(--sidebar-primary);" in active_rule.group(1)
    assert "color: var(--sidebar-primary);" in shell[shell.index(".sidebar-link.active .nav-icon"):][:120]


def test_breadcrumb_links_are_44_pixels_high_on_small_and_touch_screens():
    shell = read_css("shell.css")
    touch_rules = re.search(r"@media \(max-width: 1024px\), \(pointer: coarse\) \{(.*?)\n\}\n", shell[shell.index(".breadcrumb .breadcrumb-current"):], re.DOTALL)

    assert touch_rules is not None
    assert re.search(r"\.breadcrumb a \{[^}]*display: inline-flex;[^}]*min-height: 2\.75rem;", touch_rules.group(1))


def test_quiz_script_keeps_the_selected_choice_above_the_sticky_bar():
    script = (FRONTEND_FOLDER / "static" / "js" / "qcm.js").read_text()

    # clavier (focusin) et toucher (change) ; position visée absolue, compatible avec le défilement fluide de la page
    assert 'addEventListener("focusin"' in script and 'addEventListener("change"' in script
    assert 'getComputedStyle(navigationBar).position !== "sticky"' in script
    assert "window.scrollTo({ top: window.scrollY + shift })" in script
    assert 'addEventListener("load"' in script


def test_dialog_returns_the_focus_to_its_opener_and_nothing_blocks_escape():
    # navigateur indépendant du harnais : Échap ferme le <dialog> natif, « close » rend le focus au bouton d'ouverture
    navigation = (FRONTEND_FOLDER / "static" / "js" / "navigation.js").read_text()

    assert 'document.addEventListener("close"' in navigation and "opener.focus();" in navigation
    assert 'addEventListener("cancel"' not in navigation
    # le seul gestionnaire d'Échap ferme le menu, et seulement s'il est ouvert : il n'intercepte pas celui du dialogue
    assert navigation.count('"Escape"') == 1 and 'key === "Escape" && sidebar.classList.contains("is-open")' in navigation


TICKET_TEMPLATES = [
    "admin/tickets.html",
    "admin/ticket_detail.html",
    "admin/dashboard.html",
    "assistance.html",
    "teacher/assistance.html",
    "ticket_detail.html",
]


@pytest.mark.parametrize("template_name", TICKET_TEMPLATES)
def test_ticket_templates_take_their_status_words_from_the_shared_macro(template_name):
    # « Actif », « Résolu » et « Archivé » ne sont écrits qu'à un endroit : la liste, le détail, le tableau de bord
    # et les espaces élève et professeur ne peuvent plus dire « Active » ici et « En attente de traitement » là
    template = (FRONTEND_FOLDER / "templates" / template_name).read_text()

    assert "ticket_status_badge(" in template
    assert not re.search(r'badge\("(Active?|Actifs?|Résolus?|Archivés?|En attente de traitement)"', template)
    labels = (FRONTEND_FOLDER / "templates" / "components" / "ticket_labels.html").read_text()
    assert 'badge("Actif", "warning")' in labels and 'badge("Résolu", "success")' in labels and 'badge("Archivé", "muted")' in labels


def test_admin_ticket_row_keeps_subject_status_and_detail_access_together_on_mobile():
    css = read_css("admin.css")
    mobile = css[css.index("@media (max-width: 640px)"):]
    areas = re.search(r"\.ticket-row-admin \{[^}]*grid-template-areas:\s*(.*?);", mobile, re.DOTALL)

    assert areas is not None
    rows = re.findall(r'"([^"]+)"', areas.group(1))
    # référence, statut et flèche d'ouverture en tête, le sujet seul sur toute la largeur, puis les détails
    assert rows == ["ref status open", "subject subject subject", "meta meta meta"]
    # le sujet est un lien qui couvre toute la ligne, au toucher comme à la souris
    assert re.search(r"\.ticket-row-admin \.ticket-subject::after \{[^}]*position: absolute;[^}]*inset: 0;", css)
    assert re.search(r"\.ticket-row-admin \{[^}]*position: relative;", css)
    # un seul contour de focus, autour de la ligne
    assert re.search(r"\.ticket-row-admin:has\(\.ticket-subject:focus-visible\) \{[^}]*outline: 3px solid var\(--ui-focus\);", css)


def test_ticket_filters_are_links_that_show_the_active_one():
    template = (FRONTEND_FOLDER / "templates" / "admin" / "tickets.html").read_text()

    assert 'aria-label="Filtrer les tickets par statut"' in template
    assert 'aria-current="true"' in template
    assert "data-autosubmit" not in template
    assert 'type="search"' in template and 'name="q"' in template and 'maxlength="100"' in template


AUTH_TEMPLATES = ["login.html", "mot_de_passe.html", "premier_mot_de_passe.html", "inscription.html"]


def test_auth_form_is_one_column_that_does_not_widen_to_its_password_group():
    # sans « minmax(0, 1fr) », la piste « auto » prenait la largeur du groupe mot de passe (saisie + « Afficher » : 272 px
    # sous Chromium, 290 px sous Firefox) et le formulaire dépassait de sa carte à 320 et 340 px
    css = read_css("auth.css")
    rule = re.search(r"\n\.auth-form \{(.*?)\n\}", css, re.DOTALL)

    assert rule is not None
    assert "display: grid;" in rule.group(1)
    assert "grid-template-columns: minmax(0, 1fr);" in rule.group(1)


@pytest.mark.parametrize("template_name", AUTH_TEMPLATES)
def test_every_auth_form_uses_the_shared_auth_form_class(template_name):
    template = (FRONTEND_FOLDER / "templates" / template_name).read_text()

    assert re.search(r'<form[^>]*class="auth-form"', template)


def test_auth_fields_share_one_height_that_holds_the_44_pixel_toggle():
    css = read_css("auth.css")
    heights = re.search(r"\.auth-form \.field > input,\n\.auth-form \.input-group \{[^}]*min-height: (\d+)rem;", css)
    toggle_wrapper = re.search(r'\.auth-form \.input-group > \[data-align="inline-end"\] \{[^}]*padding-block: 0;', css)

    assert heights is not None and toggle_wrapper is not None
    # hauteur du groupe moins ses deux bordures d'un pixel : le bouton « Afficher » de 44 px y tient sans l'agrandir
    assert int(heights.group(1)) * 16 - 2 >= 44
    assert int(heights.group(1)) * 16 >= 44


def test_auth_fields_have_16_pixel_text_on_narrow_and_touch_screens():
    # en dessous, le navigateur de l'iPhone zoome la page quand un champ prend le focus
    css = read_css("auth.css")
    query = re.search(r"@media \(max-width: 1024px\), \(pointer: coarse\) \{\s*(\.auth-form .*?)\n\}\n", css, re.DOTALL)

    assert query is not None
    assert ".auth-form .field > input" in query.group(1) and ".auth-form .input-group > input" in query.group(1)
    assert "font-size: 1rem;" in query.group(1)
