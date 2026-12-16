// Lecture d'une leçon : juste après la validation de « Terminer la leçon » (son état d'envoi est géré par
// data-pending-label, voir navigation.js), la carte « Suite du parcours » est amenée à l'écran et le focus va à la
// prochaine action.

// Le navigateur gère l'ancre de l'adresse (#suite-du-parcours) à la fin du chargement et reprend alors le focus :
// la prochaine action ne le reçoit qu'ensuite.
function focusNextAction() {

    const nextAction = document.querySelector("[data-focus-after-completion]");
    const actionsCard = document.getElementById("suite-du-parcours");

    if (nextAction) {
        // preventScroll : c'est la carte entière (confirmation et boutons) qui est cadrée, pas seulement le bouton
        nextAction.focus({ preventScroll: true });
        if (actionsCard) {
            actionsCard.scrollIntoView({ block: "nearest" });
        }
    }

}

if (document.readyState === "complete") {
    window.setTimeout(focusNextAction, 0);
} else {
    window.addEventListener("load", function () {
        window.setTimeout(focusNextAction, 0);
    });
}
