// Mode sombre pour les pages dont la CSP interdit tout script en ligne (aperçu d'un cours).
// Même comportement que le script de base.html : thème lu dans localStorage, bouton « Mode sombre ».

document.addEventListener("DOMContentLoaded", function () {
    "use strict";

    const themeToggle = document.getElementById("theme-toggle");
    const themeLabel = document.getElementById("theme-label");

    // Basecoat lit la classe "dark" de <html> ; les feuilles héritées lisent encore body.dashboard-dark
    function applyTheme(isDark) {
        document.documentElement.classList.toggle("dark", isDark);
        document.body.classList.toggle("dashboard-dark", isDark);
    }

    // Sans choix enregistré, le thème suit la préférence du système
    const savedTheme = localStorage.getItem("epidev-theme");
    if (savedTheme === "dark" || (savedTheme === null && window.matchMedia("(prefers-color-scheme: dark)").matches)) {
        applyTheme(true);
    }

    function updateThemeButton() {
        const isDark = document.body.classList.contains("dashboard-dark");

        if (themeLabel) {
            themeLabel.textContent = isDark ? "Mode clair" : "Mode sombre";
        }
    }

    updateThemeButton();

    if (themeToggle) {
        themeToggle.addEventListener("click", function () {
            const isDark = !document.body.classList.contains("dashboard-dark");
            applyTheme(isDark);
            localStorage.setItem("epidev-theme", isDark ? "dark" : "light");
            updateThemeButton();
        });
    }
});
