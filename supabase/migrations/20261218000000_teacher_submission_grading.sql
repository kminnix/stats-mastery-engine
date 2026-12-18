-- Teacher submission grading updates (post-submission step/question overrides)
-- and hardened completed-assessment lockout checks across submitted and completed statuses.

ALTER TABLE public.test_access_unlocks
    ADD COLUMN IF NOT EXISTS active_launch_token text,
    ADD COLUMN IF NOT EXISTS unlocked_at timestamptz,
    ADD COLUMN IF NOT EXISTS consumed_at timestamptz;

ALTER TABLE public.test_access_unlocks ENABLE ROW LEVEL SECURITY;
GRANT SELECT ON public.test_access_unlocks TO authenticated;
DROP POLICY IF EXISTS test_access_unlocks_student_select_own ON public.test_access_unlocks;
CREATE POLICY test_access_unlocks_student_select_own ON public.test_access_unlocks
FOR SELECT TO authenticated
USING (
    student_id = auth.uid()
    AND session_id = auth.jwt()->>'session_id'
);

DROP POLICY IF EXISTS assessment_submissions_teacher_update ON public.assessment_submissions;
CREATE POLICY assessment_submissions_teacher_update ON public.assessment_submissions
FOR UPDATE TO authenticated
USING (
    EXISTS (
        SELECT 1
        FROM public.assessments a
        JOIN public.classes c ON c.id = a.class_id
        WHERE a.id = assessment_id
          AND c.teacher_id = auth.uid()
    )
)
WITH CHECK (
    EXISTS (
        SELECT 1
        FROM public.assessments a
        JOIN public.classes c ON c.id = a.class_id
        WHERE a.id = assessment_id
          AND c.teacher_id = auth.uid()
    )
);

CREATE OR REPLACE FUNCTION public.test_access_granted(p_assessment_id uuid, p_class_id uuid)
RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
    SELECT auth.uid() IS NOT NULL
      AND (
        EXISTS (
            SELECT 1 FROM public.classes
            WHERE id = p_class_id AND teacher_id = auth.uid()
        )
        OR (
            NOT EXISTS (
                SELECT 1 FROM public.assessment_submissions s
                WHERE s.assessment_id = p_assessment_id
                  AND s.student_id = auth.uid()
                  AND s.status IN ('submitted', 'completed')
            )
            AND EXISTS (
                SELECT 1 FROM public.test_access_unlocks u
                WHERE u.assessment_id = p_assessment_id
                  AND u.student_id = auth.uid()
                  AND u.session_id = auth.jwt()->>'session_id'
                  AND u.active_launch_token IS NOT NULL
                  AND EXISTS (
                      SELECT 1 FROM public.enrollments
                      WHERE class_id = p_class_id AND student_id = auth.uid()
                  )
            )
        )
      );
$$;

CREATE OR REPLACE FUNCTION public.student_assessment_list()
RETURNS SETOF jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    uid uuid := auth.uid();
BEGIN
    IF uid IS NULL THEN
        RAISE EXCEPTION 'Authentication required' USING ERRCODE = '42501';
    END IF;
    RETURN QUERY
    SELECT (to_jsonb(a) - 'config') || jsonb_build_object(
        'already_submitted', EXISTS (
            SELECT 1 FROM public.assessment_submissions s
            WHERE s.assessment_id = a.id
              AND s.student_id = uid
              AND s.status IN ('submitted', 'completed')
        ),
        'requires_access_code', a.type = 'test'
            AND NULLIF(btrim(a.config->>'access_code'), '') IS NOT NULL,
        'access_unlocked', a.type = 'test'
            AND NULLIF(btrim(a.config->>'access_code'), '') IS NOT NULL
            AND public.test_access_granted(a.id, a.class_id),
        'config', CASE
            WHEN a.type = 'test'
              AND EXISTS (
                  SELECT 1 FROM public.assessment_submissions s
                  WHERE s.assessment_id = a.id
                    AND s.student_id = uid
                    AND s.status IN ('submitted', 'completed')
              )
            THEN '{}'::jsonb
            WHEN a.type = 'test'
              AND NULLIF(btrim(a.config->>'access_code'), '') IS NOT NULL
              AND NOT public.test_access_granted(a.id, a.class_id)
            THEN '{}'::jsonb
            ELSE COALESCE(a.config, '{}'::jsonb) - 'access_code'
        END
    )
    FROM public.assessments a
    WHERE a.is_active IS TRUE
      AND EXISTS (
          SELECT 1 FROM public.enrollments e
          WHERE e.class_id = a.class_id AND e.student_id = uid
      )
    ORDER BY a.created_at DESC;
END;
$$;

DROP FUNCTION IF EXISTS public.unlock_test_access(uuid, text);
CREATE OR REPLACE FUNCTION public.unlock_test_access(p_assessment_id uuid, p_access_code text)
RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    task public.assessments%ROWTYPE;
    sid text := auth.jwt()->>'session_id';
    attempt public.test_access_attempts%ROWTYPE;
    v_launch_token text;
BEGIN
    IF auth.uid() IS NULL OR NULLIF(sid, '') IS NULL THEN
        RAISE EXCEPTION 'Authentication required' USING ERRCODE = '42501';
    END IF;
    IF EXISTS (
        SELECT 1 FROM public.assessment_submissions s
        JOIN public.assessments a ON a.id = s.assessment_id
        WHERE s.assessment_id = p_assessment_id
          AND s.student_id = auth.uid()
          AND s.status IN ('submitted', 'completed')
          AND a.type = 'test'
    ) THEN
        RETURN jsonb_build_object('status', 'already_submitted');
    END IF;
    SELECT * INTO task FROM public.assessments
    WHERE id = p_assessment_id AND is_active IS TRUE FOR SHARE;
    IF NOT FOUND OR NOT EXISTS (
        SELECT 1 FROM public.enrollments
        WHERE class_id = task.class_id AND student_id = auth.uid()
    ) THEN
        RETURN jsonb_build_object('status', 'not_found');
    END IF;
    IF task.type IS DISTINCT FROM 'test' THEN
        RETURN jsonb_build_object('status', 'unlocked', 'launch_token', NULL);
    END IF;

    INSERT INTO public.test_access_attempts (assessment_id, student_id, attempts, window_started)
    VALUES (p_assessment_id, auth.uid(), 0, now())
    ON CONFLICT (assessment_id, student_id) DO NOTHING;
    SELECT * INTO attempt FROM public.test_access_attempts
    WHERE assessment_id = p_assessment_id AND student_id = auth.uid() FOR UPDATE;
    IF attempt.window_started <= now() - interval '5 minutes' THEN
        UPDATE public.test_access_attempts SET attempts = 0, window_started = now()
        WHERE assessment_id = p_assessment_id AND student_id = auth.uid();
        attempt.attempts := 0;
    END IF;
    IF attempt.attempts >= 5 THEN
        RETURN jsonb_build_object('status', 'rate_limited');
    END IF;
    IF upper(btrim(COALESCE(p_access_code, ''))) <> upper(btrim(COALESCE(task.config->>'access_code', ''))) THEN
        UPDATE public.test_access_attempts SET attempts = attempts + 1
        WHERE assessment_id = p_assessment_id AND student_id = auth.uid();
        RETURN jsonb_build_object('status', 'incorrect');
    END IF;
    DELETE FROM public.test_access_attempts
    WHERE assessment_id = p_assessment_id AND student_id = auth.uid();

    v_launch_token := gen_random_uuid()::text;
    INSERT INTO public.test_access_unlocks
        (assessment_id, student_id, session_id, active_launch_token, unlocked_at, consumed_at)
    VALUES (p_assessment_id, auth.uid(), sid, v_launch_token, now(), NULL)
    ON CONFLICT (assessment_id, student_id, session_id)
    DO UPDATE SET active_launch_token = EXCLUDED.active_launch_token,
                  unlocked_at = EXCLUDED.unlocked_at,
                  consumed_at = NULL;
    RETURN jsonb_build_object('status', 'unlocked', 'launch_token', v_launch_token);
END;
$$;

REVOKE ALL ON FUNCTION public.unlock_test_access(uuid, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.unlock_test_access(uuid, text) TO authenticated;

CREATE OR REPLACE FUNCTION public.submit_assessment_with_details(
    p_assessment_id uuid, p_score double precision, p_responses jsonb,
    p_details jsonb, p_reset_version text
)
RETURNS void
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    task public.assessments%ROWTYPE;
    normalized_breakdown jsonb;
BEGIN
    SELECT * INTO task FROM public.assessments WHERE id = p_assessment_id FOR UPDATE;
    IF NOT FOUND OR task.is_active IS NOT TRUE OR auth.uid() IS NULL OR NOT EXISTS (
        SELECT 1 FROM public.enrollments
        WHERE class_id = task.class_id AND student_id = auth.uid()
    ) THEN
        RAISE EXCEPTION 'Assessment is not assigned to this student' USING ERRCODE = '42501';
    END IF;
    IF task.type = 'test' AND EXISTS (
        SELECT 1 FROM public.assessment_submissions
        WHERE assessment_id = p_assessment_id
          AND student_id = auth.uid()
          AND status IN ('submitted', 'completed')
    ) THEN
        RAISE EXCEPTION 'TEST_ALREADY_SUBMITTED' USING ERRCODE = '42501';
    END IF;
    IF task.type = 'test' AND NULLIF(btrim(task.config->>'access_code'), '') IS NOT NULL
        AND NOT public.test_access_granted(task.id, task.class_id) THEN
        RAISE EXCEPTION 'Test access code required' USING ERRCODE = '42501';
    END IF;
    IF task.config->>'_submission_reset_version' IS DISTINCT FROM p_reset_version THEN
        RAISE EXCEPTION 'ASSESSMENT_RESET';
    END IF;
    IF p_score IS NULL OR p_score < 0 OR p_score > 100
        OR jsonb_typeof(p_responses) IS DISTINCT FROM 'array'
        OR jsonb_typeof(p_details->'question_breakdown') IS DISTINCT FROM 'array' THEN
        RAISE EXCEPTION 'Invalid submission';
    END IF;
    IF EXISTS (
        SELECT 1 FROM jsonb_array_elements(p_details->'question_breakdown') AS entries(item)
        WHERE jsonb_typeof(item) IS DISTINCT FROM 'object'
            OR (item ? 'missed_steps' AND jsonb_typeof(item->'missed_steps') IS DISTINCT FROM 'array')
            OR (item ? 'exhausted_incorrect_steps'
                AND jsonb_typeof(item->'exhausted_incorrect_steps') IS DISTINCT FROM 'array')
            OR item ?| ARRAY['teacher_override_score', 'teacher_override_full_credit',
                             'teacher_override_original_final_correct', 'teacher_override_reviewed_at']
            OR (item->'breakdown') ?| ARRAY['teacher_override_score', 'teacher_override_full_credit',
                                             'teacher_override_original_final_correct', 'teacher_override_reviewed_at']
    ) OR EXISTS (
        SELECT 1 FROM jsonb_array_elements(p_responses) AS entries(item)
        WHERE item ?| ARRAY['teacher_override_score', 'teacher_override_full_credit',
                             'teacher_override_original_final_correct', 'teacher_override_reviewed_at']
            OR (item->'breakdown') ?| ARRAY['teacher_override_score', 'teacher_override_full_credit',
                                             'teacher_override_original_final_correct', 'teacher_override_reviewed_at']
    ) THEN
        RAISE EXCEPTION 'Invalid question breakdown';
    END IF;
    SELECT COALESCE(jsonb_agg(item || jsonb_build_object(
        'missed_steps', COALESCE(item->'missed_steps', '[]'::jsonb)
    ) ORDER BY position), '[]'::jsonb)
    INTO normalized_breakdown
    FROM jsonb_array_elements(p_details->'question_breakdown') WITH ORDINALITY AS entries(item, position);
    p_details := jsonb_set(p_details, '{question_breakdown}', normalized_breakdown);
    INSERT INTO public.assessment_submissions
        (assessment_id, student_id, status, score, responses, details, submitted_at)
    VALUES (p_assessment_id, auth.uid(), 'submitted', p_score, p_responses, p_details, now())
    ON CONFLICT (assessment_id, student_id) DO UPDATE SET
        status = EXCLUDED.status, score = EXCLUDED.score, responses = EXCLUDED.responses,
        details = EXCLUDED.details, submitted_at = EXCLUDED.submitted_at;
    IF task.type = 'test' THEN
        UPDATE public.test_access_unlocks
        SET active_launch_token = NULL, consumed_at = now()
        WHERE assessment_id = p_assessment_id
          AND student_id = auth.uid();
    END IF;
END;
$$;
