// Navigation commune : menu des petits écrans, lien d'évitement et confirmations.

(function () {
    "use strict";

    const DESKTOP_QUERY = window.matchMedia("(min-width: 1025px)");
    const MAIN_CONTENT_ID = "contenu-principal";

    // Le lien « Aller au contenu » (base.html) vise la zone principale de la page.
    function markMainContent() {
        const target = document.querySelector(".dashboard-content")
            || document.querySelector("main");
        if (target && !document.getElementById(MAIN_CONTENT_ID)) {
            target.id = MAIN_CONTENT_ID;
            target.setAttribute("tabindex", "-1");
        }
    }

    function setMenuState(sidebar, toggle, isOpen) {
        const label = toggle.querySelector(".sidebar-toggle-label");
        sidebar.classList.toggle("is-open", isOpen);
        toggle.setAttribute("aria-expanded", String(isOpen));
        if (label) {
            label.textContent = isOpen ? "Fermer" : "Menu";
        }
    }

    function setUpSidebar(sidebar) {
        const toggle = sidebar.querySelector(".sidebar-toggle");
        if (!toggle) {
            return;
        }

        toggle.addEventListener("click", function () {
            setMenuState(sidebar, toggle, toggle.getAttribute("aria-expanded") !== "true");
        });

        // Échap referme le menu et rend le focus au bouton.
        sidebar.addEventListener("keydown", function (event) {
            if (event.key === "Escape" && sidebar.classList.contains("is-open")) {
                setMenuState(sidebar, toggle, false);
                toggle.focus();
            }
        });

        // Un clic hors du menu le referme.
        document.addEventListener("click", function (event) {
            if (sidebar.classList.contains("is-open") && !sidebar.contains(event.target)) {
                setMenuState(sidebar, toggle, false);
            }
        });

        // Le menu fixe du grand écran n'a pas d'état ouvert ou fermé.
        DESKTOP_QUERY.addEventListener("change", function (event) {
            if (event.matches) {
                setMenuState(sidebar, toggle, false);
            }
        });
    }

    // Un formulaire marqué data-confirm demande une confirmation avant l'envoi.
    function setUpConfirmations() {
        document.addEventListener("submit", function (event) {
            const form = event.target;
            const message = form.getAttribute && form.getAttribute("data-confirm");
            if (message && !window.confirm(message)) {
                event.preventDefault();
            }
        });
    }

    // Les pages publiques n'ont qu'un thème clair : on retire le thème sombre enregistré par base.html.
    function keepPublicPagesLight() {
        if (!document.querySelector(".dashboard-page")) {
            document.body.classList.remove("dashboard-dark");
            document.documentElement.classList.remove("dark");
        }
    }

    // Boîtes de dialogue natives (<dialog class="dialog">) : data-dialog-open="id" l'ouvre, data-dialog-close
    // la ferme, un clic sur le fond aussi. Le focus revient au bouton qui l'a ouverte.
    function setUpDialogs() {
        const openers = new WeakMap();

        document.addEventListener("click", function (event) {
            const opener = event.target.closest && event.target.closest("[data-dialog-open]");
            const closer = event.target.closest && event.target.closest("[data-dialog-close]");

            if (opener) {
                const dialog = document.getElementById(opener.getAttribute("data-dialog-open"));
                if (dialog && typeof dialog.showModal === "function") {
                    openers.set(dialog, opener);
                    dialog.showModal();
                }
            } else if (closer) {
                const dialog = closer.closest("dialog");
                if (dialog) {
                    dialog.close();
                }
            }
        });

        // Fermer par le fond : le clic doit commencer et finir sur le fond (pas sur une sélection de texte)
        document.addEventListener("pointerdown", function (event) {
            if (event.target.matches && event.target.matches("dialog.dialog")) {
                event.target.dataset.backdropPress = "true";
            }
        });
        document.addEventListener("click", function (event) {
            const dialog = event.target;
            if (dialog.matches && dialog.matches("dialog.dialog") && dialog.dataset.backdropPress === "true") {
                dialog.dataset.backdropPress = "false";
                dialog.close();
            }
        });

        document.addEventListener("close", function (event) {
            const opener = openers.get(event.target);
            if (opener && opener.isConnected) {
                opener.focus();
            }
        }, true);
    }

    // Un tableau plus large que son cadre défile : le cadre doit alors être atteignable au clavier.
    function updateScrollableRegions() {
        document.querySelectorAll("pre").forEach(function (block) {
            if (block.scrollWidth > block.clientWidth + 1) {
                block.setAttribute("tabindex", "0");
            } else {
                block.removeAttribute("tabindex");
            }
        });

        const selector = '[class*="table-wrapper"], [class*="table-container"], .table-scroll, .lesson-content table, .course-preview-lesson table';
        document.querySelectorAll(selector).forEach(function (region) {
            if (region.scrollWidth > region.clientWidth + 1) {
                const section = region.closest("section, article");
                const heading = section ? section.querySelector("h2, h3") : null;
                region.setAttribute("tabindex", "0");
                // un <table> garde son rôle : seul un cadre autour du tableau devient une « région »
                if (region.tagName !== "TABLE") {
                    region.setAttribute("role", "region");
                }
                region.setAttribute(
                    "aria-label",
                    (heading ? heading.textContent.trim() + " : " : "") + "tableau à faire défiler horizontalement"
                );
            } else {
                region.removeAttribute("tabindex");
                if (region.tagName !== "TABLE") {
                    region.removeAttribute("role");
                }
                region.removeAttribute("aria-label");
            }
        });
    }

    // Un champ marqué data-autosubmit envoie son formulaire dès qu'il change.
    function setUpAutosubmit() {
        document.addEventListener("change", function (event) {
            const field = event.target;
            if (field.matches && field.matches("[data-autosubmit]") && field.form) {
                field.form.submit();
            }
        });
    }

    // Un lien marqué data-history-back revient à la page précédente du site, s'il y en a une.
    function setUpHistoryBack() {
        document.addEventListener("click", function (event) {
            const link = event.target.closest && event.target.closest("[data-history-back]");
            if (link && window.history.length > 1 && document.referrer.startsWith(window.location.origin)) {
                event.preventDefault();
                window.history.back();
            }
        });
    }

    // Un formulaire marqué data-pending-label désactive tous ses boutons d'envoi pendant la soumission (empêche un
    // second envoi pendant que la réponse arrive) ; seul le bouton réellement cliqué (event.submitter) annonce
    // l'attente. Un retour en arrière depuis le cache du navigateur (bfcache) les réactive.
    function setUpPendingSubmit() {
        document.addEventListener("submit", function (event) {
            const form = event.target;
            const pendingLabel = form.dataset && form.dataset.pendingLabel;
            if (!pendingLabel) {
                return;
            }
            const clicked = event.submitter || form.querySelector("button[type='submit']");
            form.querySelectorAll("button[type='submit']").forEach(function (button) {
                button.dataset.idleLabel = button.innerHTML;
                button.disabled = true;
            });
            if (clicked) {
                clicked.setAttribute("aria-busy", "true");
                clicked.textContent = pendingLabel;
            }
        });

        window.addEventListener("pageshow", function (event) {
            if (!event.persisted) {
                return;
            }
            document.querySelectorAll("button[data-idle-label]").forEach(function (button) {
                button.disabled = false;
                button.removeAttribute("aria-busy");
                button.innerHTML = button.dataset.idleLabel;
                delete button.dataset.idleLabel;
            });
        });
    }

    document.addEventListener("DOMContentLoaded", function () {
        keepPublicPagesLight();
        markMainContent();
        document.querySelectorAll(".dashboard-sidebar").forEach(setUpSidebar);
        setUpConfirmations();
        setUpAutosubmit();
        setUpHistoryBack();
        setUpPendingSubmit();
        setUpDialogs();
        updateScrollableRegions();
        window.addEventListener("resize", updateScrollableRegions);
    });
})();
