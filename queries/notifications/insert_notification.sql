-- Crée une notification non lue pour un utilisateur.
INSERT INTO notifications (user_id, type, title, message)
VALUES (:user_id, :type, :title, :message);
