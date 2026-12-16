// Page d'une question de QCM : à l'arrivée, le focus va à la question (un lecteur d'écran la lit, puis Tab atteint le premier choix)
// au lieu de repartir du haut de page, après le menu et le fil d'Ariane.
// Sur écran étroit, la barre « Précédent / Question suivante » est collée au bas de l'écran (position: sticky) : elle recouvre
// ce qui défile dessous. Le script garde chaque choix entièrement visible, au-dessus d'elle et sous la barre supérieure,
// quand l'élève le sélectionne, au clavier comme au toucher, et à l'arrivée si tous les choix tiennent à l'écran.

document.addEventListener("DOMContentLoaded", function () {

    const GAP_IN_PIXELS = 16;
    const question = document.getElementById("quiz-question");
    const navigationBar = document.querySelector(".quiz-navigation");
    const choices = document.querySelector(".quiz-options");

    if (question) {
        question.focus({ preventScroll: true });
    }

    // Bords de la zone où un choix est lisible : sous la barre supérieure fixe (si elle l'est), au-dessus de la barre collée
    function visibleBand() {
        if (!navigationBar || getComputedStyle(navigationBar).position !== "sticky") {
            return null;
        }
        const topbar = document.querySelector(".dashboard-sidebar");
        const topEdge = topbar && getComputedStyle(topbar).position === "sticky" ? topbar.getBoundingClientRect().bottom : 0;
        return {
            top: topEdge + GAP_IN_PIXELS,
            bottom: navigationBar.getBoundingClientRect().top - GAP_IN_PIXELS
        };
    }

    // Fait défiler la page du minimum nécessaire pour que l'élément soit dans la zone lisible ; s'il est plus haut que la zone,
    // son début reste visible. La position visée est absolue : elle ne dépend pas d'un défilement fluide encore en cours.
    function scrollIntoBand(element) {
        const band = visibleBand();
        if (!band) {
            return;
        }
        const rect = element.getBoundingClientRect();
        let shift = 0;
        if (rect.bottom > band.bottom) {
            shift = Math.min(rect.bottom - band.bottom, rect.top - band.top);
        } else if (rect.top < band.top) {
            shift = rect.top - band.top;
        }
        if (Math.abs(shift) >= 1) {
            window.scrollTo({ top: window.scrollY + shift });
        }
    }

    function revealChoice(event) {
        const choice = event.target.closest && event.target.closest(".quiz-option");
        if (choice) {
            window.requestAnimationFrame(function () {
                scrollIntoBand(choice);
            });
        }
    }

    if (choices) {
        // focusin : navigation au clavier (Tab, flèches) ; change : toucher, y compris là où toucher ne donne pas le focus
        choices.addEventListener("focusin", revealChoice);
        choices.addEventListener("change", revealChoice);

        // À l'arrivée, après la restauration du défilement par le navigateur : si tous les choix tiennent dans la zone
        // lisible, on les montre en entier plutôt que de laisser le dernier sous la barre.
        window.addEventListener("load", function () {
            window.setTimeout(function () {
                const band = visibleBand();
                if (band && choices.getBoundingClientRect().height <= band.bottom - band.top) {
                    scrollIntoBand(choices);
                }
            }, 0);
        });
    }

});
