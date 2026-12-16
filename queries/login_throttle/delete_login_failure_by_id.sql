-- Efface la tentative enregistrée d'avance quand le mot de passe s'avère correct.
DELETE FROM login_failures
WHERE id = :id;
