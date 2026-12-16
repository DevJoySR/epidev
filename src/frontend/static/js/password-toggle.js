// Bouton « Afficher / Masquer » d'un champ de mot de passe : un bouton data-password-toggle="<id du champ>" bascule son type.
(function () {
    "use strict";

    function setUpPasswordToggles() {
        document.querySelectorAll("[data-password-toggle]").forEach(function (button) {
            const field = document.getElementById(button.dataset.passwordToggle);
            if (!field) {
                return;
            }
            button.addEventListener("click", function () {
                const show = field.type === "password";
                field.type = show ? "text" : "password";
                button.textContent = show ? "Masquer" : "Afficher";
                button.setAttribute("aria-pressed", String(show));
                button.setAttribute("aria-label", show ? button.dataset.hideLabel : button.dataset.showLabel);
            });
        });
    }

    document.addEventListener("DOMContentLoaded", setUpPasswordToggles);
})();
