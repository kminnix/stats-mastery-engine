ALTER TABLE public.test_access_unlocks
    ADD COLUMN IF NOT EXISTS active_launch_token text,
    ADD COLUMN IF NOT EXISTS unlocked_at timestamptz,
    ADD COLUMN IF NOT EXISTS consumed_at timestamptz;

CREATE TABLE IF NOT EXISTS public.test_student_question_versions (
    assessment_id uuid NOT NULL REFERENCES public.assessments(id) ON DELETE CASCADE,
    student_id uuid NOT NULL,
    regen_nonce integer NOT NULL DEFAULT 0,
    question_seeds jsonb NOT NULL DEFAULT '{}'::jsonb,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (assessment_id, student_id)
);

REVOKE ALL ON public.test_student_question_versions FROM PUBLIC, anon, authenticated;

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
                  AND s.status = 'submitted'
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
            WHERE s.assessment_id = a.id AND s.student_id = uid AND s.status = 'submitted'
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
                  WHERE s.assessment_id = a.id AND s.student_id = uid AND s.status = 'submitted'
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
          AND s.status = 'submitted'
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
BEGIN
    SELECT * INTO task FROM public.assessments WHERE id = p_assessment_id FOR UPDATE;
    IF NOT FOUND OR task.is_active IS NOT TRUE OR auth.uid() IS NULL OR NOT EXISTS (
        SELECT 1 FROM public.enrollments
        WHERE class_id = task.class_id AND student_id = auth.uid()
    ) THEN
        RAISE EXCEPTION 'Assessment is not assigned to this student' USING ERRCODE = '42501';
    END IF;
    IF EXISTS (
        SELECT 1 FROM public.assessment_submissions
        WHERE assessment_id = p_assessment_id AND student_id = auth.uid() AND status = 'submitted'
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
    INSERT INTO public.assessment_submissions
        (assessment_id, student_id, status, score, responses, details, submitted_at)
    VALUES (p_assessment_id, auth.uid(), 'submitted', p_score, p_responses, p_details, now())
    ON CONFLICT (assessment_id, student_id) DO UPDATE SET
        status = EXCLUDED.status, score = EXCLUDED.score, responses = EXCLUDED.responses,
        details = EXCLUDED.details, submitted_at = EXCLUDED.submitted_at;
END;
$$;

CREATE OR REPLACE FUNCTION public.reset_student_assessment_attempt(p_assessment_id uuid, p_student_id uuid)
RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    task public.assessments%ROWTYPE;
BEGIN
    SELECT * INTO task FROM public.assessments WHERE id = p_assessment_id;
    IF NOT FOUND OR NOT EXISTS (
        SELECT 1 FROM public.classes c
        WHERE c.id = task.class_id AND c.teacher_id = auth.uid()
    ) OR NOT EXISTS (
        SELECT 1 FROM public.profiles p WHERE p.id = auth.uid() AND p.role = 'teacher'
    ) THEN
        RAISE EXCEPTION 'Forbidden' USING ERRCODE = '42501';
    END IF;
    DELETE FROM public.assessment_submissions
    WHERE assessment_id = p_assessment_id AND student_id = p_student_id;
    DELETE FROM public.test_access_unlocks
    WHERE assessment_id = p_assessment_id AND student_id = p_student_id;
    DELETE FROM public.test_student_question_versions
    WHERE assessment_id = p_assessment_id AND student_id = p_student_id;
    BEGIN
        DELETE FROM public.assessment_drafts
        WHERE assessment_id = p_assessment_id AND student_id = p_student_id;
    EXCEPTION WHEN undefined_table THEN
        NULL;
    END;
    RETURN jsonb_build_object('status', 'reset');
END;
$$;

CREATE OR REPLACE FUNCTION public.regenerate_student_unanswered_questions(p_assessment_id uuid, p_student_id uuid)
RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    task public.assessments%ROWTYPE;
    nonce integer;
BEGIN
    SELECT * INTO task FROM public.assessments WHERE id = p_assessment_id;
    IF NOT FOUND OR NOT EXISTS (
        SELECT 1 FROM public.classes c
        WHERE c.id = task.class_id AND c.teacher_id = auth.uid()
    ) OR NOT EXISTS (
        SELECT 1 FROM public.profiles p WHERE p.id = auth.uid() AND p.role = 'teacher'
    ) THEN
        RAISE EXCEPTION 'Forbidden' USING ERRCODE = '42501';
    END IF;
    INSERT INTO public.test_student_question_versions (assessment_id, student_id, regen_nonce)
    VALUES (p_assessment_id, p_student_id, 1)
    ON CONFLICT (assessment_id, student_id)
    DO UPDATE SET regen_nonce = public.test_student_question_versions.regen_nonce + 1,
                  updated_at = now()
    RETURNING regen_nonce INTO nonce;
    DELETE FROM public.test_access_unlocks
    WHERE assessment_id = p_assessment_id AND student_id = p_student_id;
    RETURN jsonb_build_object('status', 'regenerated', 'regen_nonce', nonce);
END;
$$;

REVOKE ALL ON FUNCTION public.reset_student_assessment_attempt(uuid, uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.regenerate_student_unanswered_questions(uuid, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.reset_student_assessment_attempt(uuid, uuid) TO authenticated;
GRANT EXECUTE ON FUNCTION public.regenerate_student_unanswered_questions(uuid, uuid) TO authenticated;
