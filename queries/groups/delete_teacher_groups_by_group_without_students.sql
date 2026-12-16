-- Retire un groupe à ses professeurs seulement s'il n'a plus aucun élève (suppression du groupe) ; première écriture de la transaction, elle prend le verrou d'écriture avant ce contrôle.
DELETE FROM teacher_groups
WHERE group_id = :group_id
  AND NOT EXISTS (
      SELECT 1
      FROM users
      WHERE group_id = :group_id
  );
