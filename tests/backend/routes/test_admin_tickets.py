"""Vérifie la liste, la recherche et les actions des tickets de l'administrateur (`routes/admin.py`)."""
import re
from contextlib import closing
from html import unescape
from http import HTTPStatus
from urllib.parse import parse_qs, urlsplit

import pytest
from markupsafe import escape

from backend import messages
from backend.security import SESSION_CSRF_TOKEN_KEY, UserLevel
from common.data_query import load_query
from common.database import get_connection

STUDENT, TEACHER, ADMIN = UserLevel.STUDENT, UserLevel.TEACHER, UserLevel.ADMIN
LIST_URL = "/admin/tickets"
STATUS_LABELS = {"active": "Actif", "resolved": "Résolu", "archived": "Archivé"}


def set_user_name(database_file, user_id, first_name, last_name):
    with closing(get_connection(database_file)) as connection, connection:
        connection.execute(
            "UPDATE users SET first_name = ?, last_name = ? WHERE id = ?",
            (first_name, last_name, user_id),
        )


@pytest.fixture
def ticket_book(app, log_in, create_user, database_file):
    # Cinq tickets de trois demandeurs : trois actifs, un résolu et un archivé
    # (le résolu et l'archivé le sont aussi dans « Tous »).
    requesters = {}
    for key, email, level, first, last in (
        ("lucas", "lucas@epitech.eu", STUDENT, "Lucas", "Moreau"),
        ("lea", "lea@epitech.eu", STUDENT, "Léa", "Simon"),
        ("pierre", "pierre@epitech.eu", TEACHER, "Pierre", "Martin"),
    ):
        user_id = create_user(email=email, level=level)
        set_user_name(database_file, user_id, first, last)
        requesters[key] = user_id
    tickets = {}
    with closing(get_connection(database_file)) as connection, connection:
        for key, requester, subject, category, created_at in (
            ("certificate", "lucas", "Certificat Python non reçu", "certificat", "2026-12-10 09:05:00"),
            ("quiz", "lea", "QCM bloqué à la question 2", "qcm", "2026-12-11 15:30:00"),
            ("import", "pierre", "Import de cours pour Web B", "groupe", "2026-12-12 07:50:00"),
            ("video", "lucas", "Vidéo impossible à ouvrir", "technique", "2026-12-13 18:20:00"),
            ("percent", "lea", "Remise de 100% pour le prix_spécial", None, "2026-12-14 10:10:00"),
        ):
            ticket_id = connection.execute(
                load_query("tickets/insert_ticket"),
                {"user_id": requesters[requester], "subject": subject, "category": category},
            ).lastrowid
            connection.execute(
                "UPDATE tickets SET created_at = ? WHERE id = ?", (created_at, ticket_id)
            )
            tickets[key] = ticket_id
        connection.execute(load_query("tickets/update_ticket_status"), {"id": tickets["import"], "status": "resolved"})
        connection.execute(load_query("tickets/update_ticket_status"), {"id": tickets["video"], "status": "resolved"})
        connection.execute(load_query("tickets/archive_ticket"), {"id": tickets["video"]})
    admin_client = app.test_client()
    log_in(admin_client, level=ADMIN)
    return {"client": admin_client, "tickets": tickets, "requesters": requesters}


def csrf_form(test_client, form=None):
    test_client.get(LIST_URL)
    with test_client.session_transaction() as session:
        token = session.setdefault(SESSION_CSRF_TOKEN_KEY, "jeton-valide")
    return {**(form or {}), "csrf_token": token}


def list_page(book, **query):
    response = book["client"].get(LIST_URL, query_string=query)
    assert response.status_code == HTTPStatus.OK
    return response.get_data(as_text=True)


def text_of(html):
    # texte visible de la page : sans balises, entités décodées, espaces réduits
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


def listed_subjects(html):
    return re.findall(r'class="ticket-subject"[^>]*>\s*(.*?)\s*</a>', html, re.DOTALL)


def listed_references(html):
    return re.findall(r'class="ticket-ref">#(TK-\d+)<', html)


def counters(html):
    nav = re.search(r'<nav class="ticket-filters".*?</nav>', html, re.DOTALL).group(0)
    found = re.findall(r'(Actifs|Résolus|Archivés|Tous)\s*<span class="ticket-count"><span class="visually-hidden">: </span>(\d+)', nav)
    return {label: int(count) for label, count in found}


def active_filter(html):
    nav = re.search(r'<nav class="ticket-filters".*?</nav>', html, re.DOTALL).group(0)
    current = re.findall(r'<a[^>]*aria-current="true"[^>]*>\s*(\w+)', nav)
    assert len(current) == 1
    return current[0]


def chip_arguments(html, label):
    # arguments d'adresse du compteur « label »
    nav = re.search(r'<nav class="ticket-filters".*?</nav>', html, re.DOTALL).group(0)
    href = re.search(r'href="([^"]*)"[^>]*>\s*' + label + r'\s*<span', nav, re.DOTALL).group(1)
    return parse_qs(urlsplit(href.replace("&amp;", "&")).query)


def reference_of(book, key):
    return f"TK-{book['tickets'][key]:03d}"


@pytest.mark.parametrize(
    "search, expected",
    [
        ("certificat", {"certificate"}),
        ("CERTIFICAT PYTHON", {"certificate"}),
        ("Moreau", {"certificate", "video"}),
        ("lucas moreau", {"certificate", "video"}),
        ("Moreau Lucas", {"certificate", "video"}),
        ("Pierre", {"import"}),
        ("Web B", {"import"}),
        ("introuvable", set()),
    ],
)
def test_search_finds_tickets_by_subject_and_requester_in_every_status(ticket_book, search, expected):
    html = list_page(ticket_book, status="all", q=search)

    tickets = ticket_book["tickets"]
    assert set(listed_references(html)) == {f"TK-{tickets[key]:03d}" for key in expected}


@pytest.mark.parametrize("typed", ["{ref}", "#{ref}", "{ref_lower}", "#{ref_lower}", "{number}"])
def test_search_finds_a_ticket_by_its_reference_with_or_without_the_hash(ticket_book, typed):
    reference = reference_of(ticket_book, "quiz")
    search = typed.format(ref=reference, ref_lower=reference.lower(), number=f"{ticket_book['tickets']['quiz']:03d}")

    html = list_page(ticket_book, status="all", q=search)

    assert reference in listed_references(html)


def test_search_percent_and_underscore_are_ordinary_characters(ticket_book):
    percent = list_page(ticket_book, status="all", q="100%")
    underscore = list_page(ticket_book, status="all", q="prix_spé")
    only_percent = list_page(ticket_book, status="all", q="%")
    joker = list_page(ticket_book, status="all", q="prix?spé")
    wildcard_underscore = list_page(ticket_book, status="all", q="_")

    expected = [reference_of(ticket_book, "percent")]
    assert listed_references(percent) == expected
    assert listed_references(underscore) == expected
    # « % » et « _ » ne sont pas des jokers : seul le sujet qui les contient répond
    assert listed_references(only_percent) == expected
    assert listed_references(wildcard_underscore) == expected
    assert listed_references(joker) == []


def test_search_combines_with_each_status_filter_and_the_counters_follow_it(ticket_book):
    without_search = list_page(ticket_book)
    assert counters(without_search) == {"Actifs": 3, "Résolus": 1, "Archivés": 1, "Tous": 5}
    assert active_filter(without_search) == "Actifs"

    lucas_all = list_page(ticket_book, status="all", q="Lucas")
    lucas_active = list_page(ticket_book, q="Lucas")
    lucas_archived = list_page(ticket_book, status="archived", q="Lucas")
    lucas_resolved = list_page(ticket_book, status="resolved", q="Lucas")

    # les compteurs comptent les tickets que la recherche trouve, par statut
    for html in (lucas_all, lucas_active, lucas_archived, lucas_resolved):
        assert counters(html) == {"Actifs": 1, "Résolus": 0, "Archivés": 1, "Tous": 2}
    assert listed_references(lucas_all) == [reference_of(ticket_book, "certificate"), reference_of(ticket_book, "video")]
    assert listed_references(lucas_active) == [reference_of(ticket_book, "certificate")]
    assert listed_references(lucas_archived) == [reference_of(ticket_book, "video")]
    assert listed_references(lucas_resolved) == []
    assert (active_filter(lucas_all), active_filter(lucas_archived)) == ("Tous", "Archivés")


def test_the_filter_counters_are_links_that_keep_the_search(ticket_book):
    html = list_page(ticket_book, q="Lucas")

    assert chip_arguments(html, "Archivés") == {"status": ["archived"], "q": ["Lucas"]}
    assert chip_arguments(html, "Tous") == {"status": ["all"], "q": ["Lucas"]}
    # le filtre par défaut n'apparaît pas dans l'adresse
    assert chip_arguments(html, "Actifs") == {"q": ["Lucas"]}
    assert chip_arguments(list_page(ticket_book, status="archived"), "Résolus") == {"status": ["resolved"]}


def test_search_and_filter_are_kept_in_the_form_and_in_the_links_to_the_detail(ticket_book):
    html = list_page(ticket_book, status="all", q="Lucas")

    assert 'name="q"' in html and 'value="Lucas"' in html
    assert re.search(r'<input type="hidden" name="status" value="all">', html)
    detail_links = re.findall(r'class="ticket-subject" href="([^"]*)"', html)
    assert len(detail_links) == 2
    for link in detail_links:
        assert parse_qs(urlsplit(link.replace("&amp;", "&")).query) == {"status": ["all"], "q": ["Lucas"]}
    assert "2 tickets (tous statuts) pour « Lucas »" in text_of(html)
    assert "Effacer la recherche" in html


def test_search_without_result_shows_a_clear_empty_state_with_a_way_out(ticket_book):
    html = text_of(list_page(ticket_book, status="resolved", q="Moreau"))

    assert "Aucun ticket ne correspond à « Moreau »." in html
    assert "Vérifiez la référence, le sujet ou le nom du demandeur." in html
    assert "0 ticket résolu pour « Moreau »" in html
    assert "Effacer la recherche" in html
    # des tickets existent dans d'autres statuts : le lien les propose
    assert "Voir les 2 tickets trouvés dans les autres statuts" in html
    nothing = text_of(list_page(ticket_book, status="all", q="zzz"))
    assert "Aucun ticket ne correspond à « zzz »." in nothing
    assert "dans les autres statuts" not in nothing


def test_the_empty_states_without_search_depend_on_the_filter(ticket_book, database_file):
    assert "Aucun ticket résolu." not in list_page(ticket_book, status="resolved")
    with closing(get_connection(database_file)) as connection, connection:
        connection.execute(load_query("tickets/update_ticket_status"), {"id": ticket_book["tickets"]["import"], "status": "active"})
    no_resolved = text_of(list_page(ticket_book, status="resolved"))

    assert "Aucun ticket résolu." in no_resolved
    assert "Voir tous les tickets" in no_resolved
    with closing(get_connection(database_file)) as connection, connection:
        connection.execute("DELETE FROM tickets")
    assert "Aucun ticket pour le moment." in list_page(ticket_book)


def test_unknown_filters_fall_back_to_the_active_tickets_and_a_long_search_is_bounded(ticket_book):
    html = list_page(ticket_book, status="tout'; DROP TABLE tickets;--", q="x" * 500)

    assert active_filter(html) == "Actifs"
    assert re.search(r'name="q"\s+value="x{100}"', html)
    assert "x" * 101 not in html


def test_the_search_is_escaped_in_the_page(ticket_book):
    html = list_page(ticket_book, q='<script>alert("x")</script>')

    assert '<script>alert("x")</script>' not in html
    assert "&lt;script&gt;" in html


def test_a_status_label_is_the_same_in_the_list_and_in_the_detail(ticket_book):
    list_html = list_page(ticket_book, status="all")

    for key, status in (("certificate", "active"), ("import", "resolved"), ("video", "archived")):
        reference = reference_of(ticket_book, key)
        row = re.search(r'<article class="ticket-row ticket-row-admin">.*?#' + reference + r'<.*?</article>', list_html, re.DOTALL).group(0)
        detail = ticket_book["client"].get(f"{LIST_URL}/{ticket_book['tickets'][key]}").get_data(as_text=True)
        heading = re.search(r'<p class="ticket-heading-meta">.*?</p>', detail, re.DOTALL).group(0)
        label = STATUS_LABELS[status]
        assert f">{label}</span>" in row
        assert f">{label}</span>" in heading
        # les anciens mots, différents d'un écran à l'autre, ont disparu
        for old_wording in (">Active<", "En attente de traitement", "Passer à Résolu"):
            assert old_wording not in row + detail


def test_categories_are_shown_the_same_way_and_dates_like_the_other_pages(ticket_book):
    list_html = list_page(ticket_book, status="all")
    detail = ticket_book["client"].get(f"{LIST_URL}/{ticket_book['tickets']['certificate']}").get_data(as_text=True)

    for label in ("Certificat", "QCM", "Groupe", "Technique", "Autre"):
        assert f'<span class="badge" data-variant="outline">{label}</span>' in list_html
    assert 'data-variant="outline">Certificat</span>' in detail
    # jour et heure de Paris (UTC + 1 en décembre), jamais la date brute de la base
    assert "Ouvert le 10/12/2026" in list_html
    assert "Ouvert le 10/12/2026 à 10:05" in detail
    assert "2026-12-10" not in list_html + detail
    # un ticket résolu dit aussi quand
    assert re.search(r"Résolu le \d\d/\d\d/\d{4}", list_html)


@pytest.mark.parametrize(
    "key, title, description",
    [
        ("certificate", "Répondre au ticket", "Répondez à la demande"),
        ("import", "Ticket résolu", "il n'accepte plus de réponse"),
        ("video", "Ticket archivé", "restaurez-le"),
    ],
)
def test_the_title_of_the_detail_page_follows_the_state_of_the_ticket(ticket_book, key, title, description):
    ticket_id = ticket_book["tickets"][key]

    html = ticket_book["client"].get(f"{LIST_URL}/{ticket_id}").get_data(as_text=True)

    assert f'<h1 class="page-title">{title}</h1>' in html
    assert f"<title>{title} #TK-{ticket_id:03d} - EpiDev</title>" in html
    assert description in unescape(html)


def form_buttons(html):
    return re.findall(r'<button type="submit"[^>]*>\s*(.*?)\s*</button>', html, re.DOTALL)


def test_the_actions_of_each_state_have_distinct_explicit_labels(ticket_book):
    def get(key):
        return ticket_book["client"].get(f"{LIST_URL}/{ticket_book['tickets'][key]}").get_data(as_text=True)

    active, resolved, archived = (unescape(get(key)) for key in ("certificate", "import", "video"))

    # le bouton de recherche de la barre latérale n'est pas dans cette page : seuls les boutons des formulaires
    assert [label for label in form_buttons(active) if label != "Déconnexion"][-2:] == ["Envoyer la réponse", "Résoudre le ticket"]
    assert [label for label in form_buttons(resolved) if label != "Déconnexion"][-1:] == ["Archiver le ticket"]
    assert [label for label in form_buttons(archived) if label != "Déconnexion"][-1:] == ["Restaurer le ticket"]
    # un ticket résolu ne propose plus de réponse ; un archivé, que sa restauration
    assert "Envoyer la réponse" not in resolved + archived
    assert "Résoudre le ticket" not in resolved + archived
    assert "Archiver le ticket" not in active + archived
    # chaque action explique son effet avant la confirmation
    assert "Il passera à « Résolu » et n'acceptera plus de réponse." in active
    assert "L'archivage sort le ticket des tickets résolus." in resolved
    assert "Le ticket redevient un ticket résolu" in archived


@pytest.mark.parametrize(
    "action, key, outcome",
    [
        ("repondre", "certificate", "Le ticket reste actif"),
        ("resoudre", "certificate", "maintenant résolu"),
        ("archiver", "import", "maintenant archivé"),
        ("restaurer", "video", "de nouveau résolu"),
    ],
)
def test_each_action_tells_the_resulting_status(ticket_book, action, key, outcome):
    client, ticket_id = ticket_book["client"], ticket_book["tickets"][key]
    form = csrf_form(client, {"message": "Voici la solution."})

    response = client.post(f"{LIST_URL}/{ticket_id}/{action}", data=form)
    page = client.get(response.headers["Location"]).get_data(as_text=True)

    assert response.status_code == HTTPStatus.FOUND
    assert outcome in unescape(page)


@pytest.mark.parametrize(
    "action, key",
    [("repondre", "certificate"), ("resoudre", "certificate"), ("archiver", "import"), ("restaurer", "video")],
)
def test_every_action_returns_to_the_detail_with_the_list_state(ticket_book, action, key):
    client, ticket_id = ticket_book["client"], ticket_book["tickets"][key]
    form = csrf_form(client, {"message": "Voici la solution."})

    response = client.post(f"{LIST_URL}/{ticket_id}/{action}?status=all&q=Lucas", data=form)

    location = urlsplit(response.headers["Location"])
    assert location.path == f"{LIST_URL}/{ticket_id}"
    assert parse_qs(location.query) == {"status": ["all"], "q": ["Lucas"]}


def test_the_detail_keeps_the_list_state_in_its_forms_and_its_way_back(ticket_book):
    client, ticket_id = ticket_book["client"], ticket_book["tickets"]["certificate"]

    html = client.get(f"{LIST_URL}/{ticket_id}", query_string={"status": "all", "q": "Lucas"}).get_data(as_text=True)

    actions = re.findall(r'<form\s+method="POST"\s+action="([^"]*)"', html)
    assert {parse_qs(urlsplit(url.replace("&amp;", "&")).query)["q"][0] for url in actions if "/admin/tickets/" in url} == {"Lucas"}
    back = re.search(r'<a class="link link-action" href="([^"]*)">(.*?)</a>', html, re.DOTALL)
    assert parse_qs(urlsplit(back.group(1).replace("&amp;", "&")).query) == {"status": ["all"], "q": ["Lucas"]}
    assert "Retour à tous les tickets · recherche « Lucas »" in text_of(back.group(2))
    assert 'class="icon icon-arrow-left"' in back.group(2)
    default = client.get(f"{LIST_URL}/{ticket_id}").get_data(as_text=True)
    assert "Retour aux tickets actifs" in default
    # sans état, les adresses restent celles d'avant la recherche
    assert f'action="{LIST_URL}/{ticket_id}/repondre"' in default


def test_an_unknown_ticket_returns_to_the_list_state(ticket_book):
    client = ticket_book["client"]

    detail = client.get(f"{LIST_URL}/9999?status=resolved&q=Lucas")
    action = client.post(f"{LIST_URL}/9999/resoudre?status=resolved&q=Lucas", data=csrf_form(client))

    for response in (detail, action):
        location = urlsplit(response.headers["Location"])
        assert location.path == LIST_URL
        assert parse_qs(location.query) == {"status": ["resolved"], "q": ["Lucas"]}
    assert str(escape(messages.ADMIN_TICKET_NOT_FOUND_ERROR)) in client.get(detail.headers["Location"]).get_data(as_text=True)


def test_the_rules_of_reply_resolution_and_archive_are_unchanged(ticket_book, database_file):
    client, tickets = ticket_book["client"], ticket_book["tickets"]

    refused_reply = client.post(f"{LIST_URL}/{tickets['import']}/repondre", data=csrf_form(client, {"message": "Trop tard"}))
    reply_page = client.get(refused_reply.headers["Location"]).get_data(as_text=True)
    refused_archive = client.post(f"{LIST_URL}/{tickets['certificate']}/archiver", data=csrf_form(client))
    archive_page = client.get(refused_archive.headers["Location"]).get_data(as_text=True)
    refused_form = client.post(f"{LIST_URL}/{tickets['certificate']}/resoudre", data={})

    assert str(escape(messages.ADMIN_TICKET_RESOLVED_ERROR)) in reply_page
    assert str(escape(messages.ADMIN_TICKET_ARCHIVE_NOT_RESOLVED_ERROR)) in archive_page
    assert refused_form.status_code == HTTPStatus.BAD_REQUEST
    with closing(get_connection(database_file)) as connection:
        assert connection.execute("SELECT COUNT(*) FROM ticket_messages").fetchone()[0] == 0
        assert connection.execute("SELECT status FROM tickets WHERE id = ?", (tickets["certificate"],)).fetchone()[0] == "active"


@pytest.mark.parametrize("level", [None, STUDENT, TEACHER])
def test_the_search_is_refused_to_the_other_roles(app, log_in, level):
    client = app.test_client()
    if level is not None:
        log_in(client, level=level)

    response = client.get(LIST_URL, query_string={"q": "Lucas", "status": "all"})

    assert response.status_code == (HTTPStatus.FOUND if level is None else HTTPStatus.FORBIDDEN)
    assert "Lucas" not in response.get_data(as_text=True)
