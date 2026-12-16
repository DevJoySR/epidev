"""Vérifie l'assainissement du HTML des cours (`backend/course_html.py`)."""

import pytest

import time

from backend.course_html import (
    MAX_LESSONS,
    HtmlProblem,
    HtmlStructureProblem,
    MediaReference,
    is_media_file_name,
    parse_course_html,
    safe_link,
    sanitize_lesson_html,
    url_scheme,
)

DANGEROUS_LINKS = [
    "javascript:alert(1)",
    "JaVaScRiPt:alert(1)",
    " \x01javascript:alert(1)",
    "java\tscript:alert(1)",
    "java\nscript:alert(1)",
    "vbscript:msgbox(1)",
    "data:text/html,<script>alert(1)</script>",
    "//evil.example/page",
    "http:alert",
    "file:///etc/passwd",
    "page.html",
    "#",
]
SAFE_LINKS = [
    "https://docs.python.org/3/",
    "http://example.org/a?b=1&c=2",
    "mailto:prof@epitech.eu",
    "#partie-2",
]
EVENT_ATTRIBUTES = [
    "onerror",
    "onclick",
    "onload",
    "onmouseover",
    "onfocus",
    "ONCLICK",
]


def lesson_html(document: str) -> str:
    parsed = parse_course_html(document, "Cours")
    assert parsed.structure_problem is None
    return parsed.lessons[0].html_content


def refused_problem(document: str) -> HtmlProblem:
    structure_problem = parse_course_html(document, "Cours").structure_problem
    assert structure_problem is not None
    return structure_problem.problem


@pytest.mark.parametrize("value", DANGEROUS_LINKS)
def test_dangerous_link_targets_are_refused(value):
    assert safe_link(value) is None


@pytest.mark.parametrize("value", SAFE_LINKS)
def test_web_mail_and_anchor_links_are_kept(value):
    assert safe_link(value) == value


def test_script_and_its_content_are_removed():
    html = lesson_html("<p>Avant</p><script>alert('x')</script><p>Après</p>")
    assert html == "<p>Avant</p><p>Après</p>"


def test_unclosed_script_refuses_the_document_instead_of_truncating_it():
    parsed = parse_course_html(
        "<p>Texte</p><script>alert(1)<p>caché</p>", "Cours"
    )
    assert parsed.structure_problem == HtmlStructureProblem(
        HtmlProblem.UNCLOSED_REMOVED_ELEMENT, "<script>"
    )


def test_unclosed_script_shown_from_the_database_hides_what_follows():
    html = sanitize_lesson_html(
        "<p>Texte</p><script>alert(1)<p>x</p>", lambda kind, name: None
    )
    assert html == "<p>Texte</p>"


@pytest.mark.parametrize(
    "tag", ['<embed src="x.swf">', '<frame src="x.html">']
)
def test_void_removed_elements_never_hide_the_rest_of_the_course(tag):
    parsed = parse_course_html(
        f'<section data-lesson="A"><p>Intro</p>{tag}<p>Important</p></section>'
        '<section data-lesson="B"><p>Leçon B</p></section>',
        "Cours",
    )
    assert [
        (lesson.title, lesson.html_content) for lesson in parsed.lessons
    ] == [
        ("A", "<p>Intro</p><p>Important</p>"),
        ("B", "<p>Leçon B</p>"),
    ]


def test_omitted_option_end_tags_do_not_hide_the_rest_of_the_course():
    html = lesson_html(
        "<p>a</p><select><option>1<option>2</select><p>suite du cours</p>"
    )
    assert html == "<p>a</p><p>suite du cours</p>"


@pytest.mark.parametrize("attribute", EVENT_ATTRIBUTES)
def test_event_handler_attributes_are_removed(attribute):
    html = lesson_html(
        f'<p {attribute}="alert(1)">x</p><img '
        f'src="a.png" {attribute}="alert(1)">'
    )
    assert "alert" not in html
    assert html == '<p>x</p><img src="a.png">'


@pytest.mark.parametrize(
    "document",
    [
        '<a href="javascript:alert(1)">x</a>',
        '<a href="&#106;avascript:alert(1)">x</a>',
        '<a href="jav&#x09;ascript:alert(1)">x</a>',
        '<a href="data:text/html;base64,PHNjcmlwdD4=">x</a>',
    ],
)
def test_javascript_and_data_links_lose_their_target(document):
    assert lesson_html(document) == "<a>x</a>"


def test_kept_link_is_escaped_and_cannot_open_the_page_to_its_target():
    html = lesson_html('<a href="https://ex.org/?q=&quot;&gt;">lien</a>')
    assert html == (
        '<a href="https://ex.org/?q=&quot;&gt;" '
        'rel="noopener noreferrer nofollow">lien</a>'
    )


@pytest.mark.parametrize(
    "document",
    [
        '<p style="background:url(javascript:alert(1))">x</p>',
        '<p style="width: expression(alert(1))">x</p>',
        "<style>@import 'https://evil.example/x.css';</style><p>x</p>",
        '<link rel="stylesheet" href="https://evil.example/x.css"><p>x</p>',
    ],
)
def test_css_never_reaches_the_lesson(document):
    assert lesson_html(document) == "<p>x</p>"


@pytest.mark.parametrize(
    "tag",
    [
        "iframe",
        "object",
        "form",
        "svg",
        "math",
        "template",
        "textarea",
        "noscript",
    ],
)
def test_active_or_embedded_content_is_removed_with_its_children(tag):
    html = lesson_html(
        f"<p>ok</p><{tag}><img src=x onerror=alert(1)>piège</{tag}>"
    )
    assert html == "<p>ok</p>"


def test_svg_with_a_nested_script_is_removed():
    assert (
        lesson_html('<p>ok</p><svg onload="x"><script>alert(1)</script></svg>')
        == "<p>ok</p>"
    )


@pytest.mark.parametrize(
    "document",
    [
        "<p>a</p><!-- <script>alert(1)</script> -->",
        "<p>a</p><![CDATA[<script>alert(1)</script>]]>",
        "<?xml version='1.0'?><p>a</p>",
        "<!DOCTYPE html><p>a</p>",
    ],
)
def test_comments_declarations_and_processing_instructions_are_removed(
    document,
):
    assert lesson_html(document) == "<p>a</p>"


def test_text_that_looks_like_html_stays_text():
    html = lesson_html(
        "<p>&lt;script&gt;alert(1)&lt;/script&gt; &amp; plus</p>"
    )
    assert html == "<p>&lt;script&gt;alert(1)&lt;/script&gt; &amp; plus</p>"


def test_attribute_value_cannot_break_out_of_its_quotes():
    html = lesson_html('<img src="a.png" alt=\'"><script>alert(1)</script>\'>')
    assert html == (
        '<img src="a.png" '
        'alt="&quot;&gt;&lt;script&gt;alert(1)&lt;/script&gt;">'
    )


def test_unknown_tags_are_removed_but_their_text_is_kept():
    assert (
        lesson_html("<p><marquee>bonjour</marquee> <blink>toi</blink></p>")
        == "<p>bonjour toi</p>"
    )


def test_class_id_and_unknown_attributes_are_removed():
    html = lesson_html(
        '<p class="sidebar" id="login" data-x="1" title="Info">x</p>'
    )
    assert html == '<p title="Info">x</p>'


def test_unclosed_tags_are_closed_and_stray_end_tags_ignored():
    assert (
        lesson_html("<div><p><b>gras</div></i>fin")
        == "<div><p><b>gras</b></p></div>fin"
    )


def test_video_is_never_autoplayed_and_always_has_controls():
    html = lesson_html(
        '<video src="demo.mp4" autoplay muted loop width="640"></video>'
    )
    assert (
        html
        == '<video src="demo.mp4" muted loop width="640" controls></video>'
    )


def test_source_type_is_forced_to_mp4():
    html = lesson_html(
        '<video><source src="demo.mp4" type="text/html"></video>'
    )
    assert (
        html
        == '<video controls><source src="demo.mp4" type="video/mp4"></video>'
    )


@pytest.mark.parametrize("value", ["100%", "1;x", "-1", "12345"])
def test_non_numeric_sizes_are_removed(value):
    assert (
        lesson_html(f'<img src="a.png" width="{value}">')
        == '<img src="a.png">'
    )


def test_media_references_are_listed_with_their_expected_kind():
    parsed = parse_course_html(
        '<img src="a.png"><video src="b.mp4" '
        'poster="c.png"><source src="d.mp4"></video>',
        "Cours",
    )
    assert parsed.references == (
        MediaReference("image", "a.png"),
        MediaReference("video", "b.mp4"),
        MediaReference("image", "c.png"),
        MediaReference("video", "d.mp4"),
    )


@pytest.mark.parametrize(
    "reference",
    [
        "https://evil.example/x.png",
        "../secret.png",
        "/etc/passwd",
        "dossier/a.png",
        "C:\\a.png",
    ],
)
def test_reference_that_is_not_a_plain_name_is_listed_but_not_written(
    reference,
):
    parsed = parse_course_html(f'<p>x</p><img src="{reference}">', "Cours")
    assert parsed.references == (MediaReference("image", reference),)
    assert parsed.lessons[0].html_content == "<p>x</p>"


def test_removed_items_are_counted_for_the_report():
    parsed = parse_course_html(
        '<p onclick="a" onclick="b">x</p><script>1</script><script>2</script>',
        "Cours",
    )
    assert dict(parsed.removed_items) == {"<script>": 2, "@onclick": 2}


@pytest.mark.parametrize(
    "name",
    ["schema.png", "Demo_1-final.mp4", "a.b.c.png"],
)
def test_plain_file_names_are_accepted(name):
    assert is_media_file_name(name)


@pytest.mark.parametrize(
    "name",
    [
        "",
        "../a.png",
        "a/../b.png",
        "/a.png",
        "a\\b.png",
        ".hidden.png",
        "a..png",
        "a b.png",
        "é.png",
        "a" * 101,
    ],
)
def test_dangerous_or_unusual_file_names_are_refused(name):
    assert not is_media_file_name(name)


def test_each_lesson_section_becomes_a_lesson_in_order():
    parsed = parse_course_html(
        "<html><body>"
        '<section data-lesson="  Les   variables "><p>Une</p></section>'
        '<section data-lesson="Les boucles"><p>Deux</p></section>'
        "</body></html>",
        "Cours",
    )
    assert [
        (lesson.title, lesson.html_content) for lesson in parsed.lessons
    ] == [
        ("Les variables", "<p>Une</p>"),
        ("Les boucles", "<p>Deux</p>"),
    ]


def test_document_without_section_is_one_lesson_named_after_the_course():
    parsed = parse_course_html("<h1>Intro</h1><p>Texte</p>", "Python débutant")
    assert [
        (lesson.title, lesson.html_content) for lesson in parsed.lessons
    ] == [("Python débutant", "<h1>Intro</h1><p>Texte</p>")]


def test_lesson_sections_may_be_wrapped_in_an_empty_container():
    parsed = parse_course_html(
        '<main><div><section data-lesson="A"><p>x</p></section></div></main>',
        "Cours",
    )
    assert [lesson.title for lesson in parsed.lessons] == ["A"]


def test_end_tag_inside_a_lesson_never_closes_the_lesson_early():
    parsed = parse_course_html(
        '<div><section data-lesson="A"><p>x</div>y</section>'
        '<section data-lesson="B">z</section></div>',
        "Cours",
    )
    assert [
        (lesson.title, lesson.html_content) for lesson in parsed.lessons
    ] == [
        ("A", "<p>xy</p>"),
        ("B", "z"),
    ]


@pytest.mark.parametrize(
    ("document", "problem"),
    [
        ("", HtmlProblem.EMPTY),
        ("   \n  ", HtmlProblem.EMPTY),
        ("<html><body></body></html>", HtmlProblem.EMPTY),
        ("<script>alert(1)</script>", HtmlProblem.EMPTY),
        (
            "<p>intro</p><section data-lesson='A'><p>x</p></section>",
            HtmlProblem.CONTENT_OUTSIDE_LESSON,
        ),
        (
            "<section data-lesson='A'><p>x</p></section><img src='a.png'>",
            HtmlProblem.CONTENT_OUTSIDE_LESSON,
        ),
        (
            "<section data-lesson='A'><section "
            "data-lesson='B'>x</section></section>",
            HtmlProblem.NESTED_LESSON,
        ),
        (
            "<section data-lesson='  '>x</section>",
            HtmlProblem.MISSING_LESSON_TITLE,
        ),
        ("<section data-lesson>x</section>", HtmlProblem.MISSING_LESSON_TITLE),
        (
            f"<section data-lesson='{'t' * 201}'>x</section>",
            HtmlProblem.LESSON_TITLE_TOO_LONG,
        ),
        (
            "<section data-lesson='A'>  <script>x</script></section>",
            HtmlProblem.EMPTY_LESSON,
        ),
    ],
)
def test_badly_structured_documents_are_refused(document, problem):
    assert refused_problem(document) == problem


def test_more_lessons_than_the_limit_are_refused():
    document = "".join(
        f'<section data-lesson="L{i}">x</section>'
        for i in range(MAX_LESSONS + 1)
    )
    assert refused_problem(document) == HtmlProblem.TOO_MANY_LESSONS


def test_exactly_the_maximum_number_of_lessons_is_accepted():
    document = "".join(
        f'<section data-lesson="L{i}">x</section>' for i in range(MAX_LESSONS)
    )
    assert len(parse_course_html(document, "Cours").lessons) == MAX_LESSONS


def test_display_sanitizing_resolves_known_media_and_removes_unknown_ones():
    stored = (
        '<img src="a.png" alt="A"><img src="inconnu.png">'
        '<video src="b.mp4" poster="a.png"></video><img src="b.mp4">'
    )
    urls = {
        ("image", "a.png"): "/medias/cours/1.png",
        ("video", "b.mp4"): "/medias/cours/2.mp4",
    }

    html = sanitize_lesson_html(
        stored, lambda kind, name: urls.get((kind, name))
    )

    assert html == (
        '<img src="/medias/cours/1.png" alt="A">'
        '<video src="/medias/cours/2.mp4" '
        'poster="/medias/cours/1.png" controls></video>'
    )


def test_display_sanitizing_neutralises_html_modified_in_the_database():
    tampered = (
        '<p onclick="x">ok</p><script>'
        'alert(1)</script><a href="javascript:x">l</a>'
    )
    assert (
        sanitize_lesson_html(tampered, lambda kind, name: None)
        == "<p>ok</p><a>l</a>"
    )


@pytest.mark.parametrize(
    "href",
    [
        "http://[oops",
        "https://[evil.example]/",
        "http://[::1",
        "https://ex.org:99999999/",
    ],
)
def test_malformed_urls_never_crash_the_import_or_the_display(href):
    # urllib.parse.urlsplit lève ValueError sur ces adresses : l'import et
    # chaque affichage de la leçon répondaient 500
    document = f'<p>x</p><a href="{href}">lien</a><img src="{href}">'
    parsed = parse_course_html(document, "Cours")
    assert parsed.structure_problem is None
    assert sanitize_lesson_html(document, lambda kind, name: None).startswith(
        "<p>x</p>"
    )


@pytest.mark.parametrize(
    ("value", "scheme"),
    [
        ("https://ex.org", "https"),
        ("JaVaScRiPt:alert(1)", "javascript"),
        ("java\tscript:alert(1)", "javascript"),
        (" \x01data:text/html,x", "data"),
        ("C:\\a.png", "c"),
        ("schema.png", ""),
        ("../a.png", ""),
        ("#partie", ""),
        ("1http:x", ""),
    ],
)
def test_url_scheme_is_read_like_a_browser(value, scheme):
    assert url_scheme(value) == scheme


def test_problem_does_not_stop_the_analysis():
    # le premier défaut est retenu, et les médias sont quand même relevés
    parsed = parse_course_html(
        '<section data-lesson="A"></section><section '
        'data-lesson="B"><img src="b.png"></section>',
        "Cours",
    )
    assert parsed.structure_problem == HtmlStructureProblem(
        HtmlProblem.EMPTY_LESSON, "A"
    )
    assert [reference.value for reference in parsed.references] == ["b.png"]


def test_nested_lesson_becomes_a_plain_section_of_the_current_lesson():
    parsed = parse_course_html(
        '<section data-lesson="A"><section '
        'data-lesson="B"><p>x</p></section></section>',
        "Cours",
    )
    assert parsed.structure_problem == HtmlStructureProblem(
        HtmlProblem.NESTED_LESSON, "B"
    )
    assert [
        (lesson.title, lesson.html_content) for lesson in parsed.lessons
    ] == [("A", "<section><p>x</p></section>")]


# Documents de moins de 1 Mo qui prenaient de plusieurs secondes à plusieurs
# minutes quand chaque fermeture parcourait la pile des balises ouvertes.
ADVERSARIAL_DOCUMENTS = {
    "imbrication profonde": "<div>" * 60000 + "x" + "</div>" * 60000,
    "fermetures orphelines": "<b>" * 20000 + "</i>" * 180000,
    "éléments retirés imbriqués": "<object>" * 60000
    + "x"
    + "</object>" * 60000,
    "fermetures orphelines dans un élément retiré": "<object>" * 10000
    + "</i>" * 180000
    + "</object>" * 10000,
}


@pytest.mark.parametrize(
    "document",
    ADVERSARIAL_DOCUMENTS.values(),
    ids=ADVERSARIAL_DOCUMENTS.keys(),
)
def test_sanitizing_stays_fast_on_adversarial_documents(document):
    assert len(document.encode()) < 1024 * 1024
    started = time.perf_counter()
    sanitize_lesson_html(document, lambda kind, name: None)
    parse_course_html(document, "Cours")
    # linéaire : moins d'une seconde ici ; quadratique : plus d'une minute
    assert time.perf_counter() - started < 10


def test_deeply_nested_output_is_balanced():
    html = sanitize_lesson_html(
        "<div>" * 1000 + "<b>x", lambda kind, name: None
    )
    assert html == "<div>" * 1000 + "<b>x</b>" + "</div>" * 1000
