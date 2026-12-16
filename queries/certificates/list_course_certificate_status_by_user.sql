-- Liste les cours accessibles à un élève avec leur avancement et, s'il existe, le certificat obtenu (« Ma progression », « Mes certificats », tableau de bord) ; `is_certifiable` est 1 quand le cours remplit les conditions de `insert_certificate` (100 % et QCM final réussi), pour ne tenter une délivrance que quand elle peut aboutir.
SELECT p.course_id, p.course_title, p.category, p.step_count, p.done_step_count, p.progress_percent, p.is_completed,
       p.is_completed = 1
           AND EXISTS (SELECT 1
                       FROM student_course_steps s
                       WHERE s.user_id = p.user_id AND s.course_id = p.course_id AND s.is_final_quiz = 1 AND s.is_done = 1) AS is_certifiable,
       ce.id AS certificate_id,
       CASE WHEN ce.id IS NULL THEN NULL ELSE printf('CERT-%03d', ce.id) END AS certificate_number,
       ce.issued_at
FROM student_course_progress p
LEFT JOIN certificates ce ON ce.user_id = p.user_id AND ce.course_id = p.course_id
WHERE p.user_id = :user_id
ORDER BY p.course_title;
