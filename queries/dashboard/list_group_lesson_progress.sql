-- Liste la progression moyenne des leçons par groupe et cours publié, en excluant les QCM et les cours pas encore ouverts.
WITH course_lesson_counts AS (
    SELECT cs.course_id, COUNT(*) AS lesson_count
    FROM course_steps cs
    JOIN lessons l ON l.id = cs.lesson_id
    WHERE l.kind = 'normal'
    GROUP BY cs.course_id
),
completed_lessons AS (
    SELECT st.user_id, st.course_id, COUNT(*) AS completed_lesson_count
    FROM student_course_steps st
    JOIN lesson_completions lc
      ON lc.user_id = st.user_id AND lc.lesson_id = st.lesson_id
    WHERE st.step_type = 'lesson' AND st.is_done = 1
    GROUP BY st.user_id, st.course_id
)
SELECT g.id AS group_id,
       g.name AS group_name,
       c.id AS course_id,
       c.title AS course_title,
       COUNT(p.user_id) AS student_count,
       clc.lesson_count,
       CASE
           WHEN COUNT(p.user_id) = 0 THEN NULL
           ELSE CAST(ROUND(AVG(
               100.0 * COALESCE(done.completed_lesson_count, 0)
               / clc.lesson_count
           )) AS INTEGER)
       END AS average_lesson_progress_percent
FROM user_groups g
JOIN group_courses gc ON gc.group_id = g.id
JOIN courses c ON c.id = gc.course_id AND c.is_published = 1
JOIN course_lesson_counts clc ON clc.course_id = c.id
LEFT JOIN student_course_progress p
  ON p.group_id = g.id AND p.course_id = c.id
LEFT JOIN completed_lessons done
  ON done.user_id = p.user_id AND done.course_id = p.course_id
GROUP BY g.id, g.name, c.id, c.title, clc.lesson_count
ORDER BY g.name, c.title;
