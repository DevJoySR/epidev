-- Enregistre un fichier d'un cours (feuille de style, image, vidéo) sous le nom aléatoire choisi par le Python pour le disque.
INSERT INTO course_assets (course_id, kind, file_name, stored_name, mime_type, size_bytes)
VALUES (:course_id, :kind, :file_name, :stored_name, :mime_type, :size_bytes);
