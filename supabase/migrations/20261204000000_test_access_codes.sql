CREATE TABLE public.test_access_unlocks (
    assessment_id uuid NOT NULL REFERENCES public.assessments(id) ON DELETE CASCADE,
    student_id uuid NOT NULL,
    session_id text NOT NULL,
    PRIMARY KEY (assessment_id, student_id, session_id)
);

CREATE TABLE public.test_access_attempts (
    assessment_id uuid NOT NULL REFERENCES public.assessments(id) ON DELETE CASCADE,
    student_id uuid NOT NULL,
    attempts integer NOT NULL,
    window_started timestamptz NOT NULL,
    PRIMARY KEY (assessment_id, student_id)
);

REVOKE ALL ON public.test_access_unlocks, public.test_access_attempts FROM PUBLIC, anon, authenticated;

CREATE FUNCTION public.test_access_granted(p_assessment_id uuid, p_class_id uuid)
RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
    SELECT auth.uid() IS NOT NULL AND (
        EXISTS (
            SELECT 1 FROM public.classes
            WHERE id = p_class_id AND teacher_id = auth.uid()
        ) OR EXISTS (
            SELECT 1 FROM public.test_access_unlocks
            WHERE assessment_id = p_assessment_id AND student_id = auth.uid()
              AND session_id = auth.jwt()->>'session_id'
              AND EXISTS (
                  SELECT 1 FROM public.enrollments
                  WHERE class_id = p_class_id AND student_id = auth.uid()
              )
        )
    );
$$;

REVOKE ALL ON FUNCTION public.test_access_granted(uuid, uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.test_access_granted(uuid, uuid) TO anon, authenticated;

ALTER TABLE public.assessments ENABLE ROW LEVEL SECURITY;
CREATE POLICY test_access_code_read_gate ON public.assessments
AS RESTRICTIVE FOR SELECT TO PUBLIC
USING (
    type IS DISTINCT FROM 'test'
    OR NULLIF(btrim(config->>'access_code'), '') IS NULL
    OR public.test_access_granted(id, class_id)
);

CREATE FUNCTION public.clear_test_access_unlocks()
RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
BEGIN
    IF OLD.config->>'access_code' IS DISTINCT FROM NEW.config->>'access_code'
        OR OLD.type IS DISTINCT FROM NEW.type
        OR OLD.class_id IS DISTINCT FROM NEW.class_id
        OR OLD.is_active IS DISTINCT FROM NEW.is_active THEN
        DELETE FROM public.test_access_unlocks WHERE assessment_id = NEW.id;
        DELETE FROM public.test_access_attempts WHERE assessment_id = NEW.id;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER clear_test_access_unlocks_after_update
AFTER UPDATE ON public.assessments
FOR EACH ROW EXECUTE FUNCTION public.clear_test_access_unlocks();

CREATE FUNCTION public.test_submission_allowed(p_assessment_id uuid)
RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
    SELECT EXISTS (
        SELECT 1 FROM public.assessments a
        WHERE a.id = p_assessment_id AND (
            a.type IS DISTINCT FROM 'test'
            OR NULLIF(btrim(a.config->>'access_code'), '') IS NULL
            OR public.test_access_granted(a.id, a.class_id)
        )
    );
$$;

REVOKE ALL ON FUNCTION public.test_submission_allowed(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.test_submission_allowed(uuid) TO anon, authenticated;

ALTER TABLE public.assessment_submissions ENABLE ROW LEVEL SECURITY;
CREATE POLICY test_access_code_submission_insert ON public.assessment_submissions
AS RESTRICTIVE FOR INSERT TO PUBLIC
WITH CHECK (public.test_submission_allowed(assessment_id));
CREATE POLICY test_access_code_submission_update ON public.assessment_submissions
AS RESTRICTIVE FOR UPDATE TO PUBLIC
USING (public.test_submission_allowed(assessment_id))
WITH CHECK (public.test_submission_allowed(assessment_id));

CREATE FUNCTION public.student_assessment_list()
RETURNS SETOF jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
BEGIN
    IF auth.uid() IS NULL THEN
        RAISE EXCEPTION 'Authentication required' USING ERRCODE = '42501';
    END IF;
    RETURN QUERY
    SELECT (to_jsonb(a) - 'config') || jsonb_build_object(
        'requires_access_code', a.type = 'test' AND NULLIF(btrim(a.config->>'access_code'), '') IS NOT NULL,
        'access_unlocked', a.type = 'test'
            AND NULLIF(btrim(a.config->>'access_code'), '') IS NOT NULL
            AND public.test_access_granted(a.id, a.class_id),
        'config', CASE
            WHEN a.type = 'test' AND NULLIF(btrim(a.config->>'access_code'), '') IS NOT NULL
                AND NOT public.test_access_granted(a.id, a.class_id)
            THEN '{}'::jsonb
            ELSE COALESCE(a.config, '{}'::jsonb) - 'access_code'
        END
    )
    FROM public.assessments a
    WHERE a.is_active IS TRUE AND EXISTS (
        SELECT 1 FROM public.enrollments e
        WHERE e.class_id = a.class_id AND e.student_id = auth.uid()
    )
    ORDER BY a.created_at DESC;
END;
$$;

REVOKE ALL ON FUNCTION public.student_assessment_list() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.student_assessment_list() TO authenticated;

CREATE FUNCTION public.unlock_test_access(p_assessment_id uuid, p_access_code text)
RETURNS text
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    task public.assessments%ROWTYPE;
    sid text := auth.jwt()->>'session_id';
    attempt public.test_access_attempts%ROWTYPE;
BEGIN
    IF auth.uid() IS NULL OR NULLIF(sid, '') IS NULL THEN
        RAISE EXCEPTION 'Authentication required' USING ERRCODE = '42501';
    END IF;
    SELECT * INTO task FROM public.assessments
    WHERE id = p_assessment_id AND is_active IS TRUE FOR SHARE;
    IF NOT FOUND OR NOT EXISTS (
        SELECT 1 FROM public.enrollments
        WHERE class_id = task.class_id AND student_id = auth.uid()
    ) THEN
        RETURN 'not_found';
    END IF;
    IF task.type IS DISTINCT FROM 'test' OR NULLIF(btrim(task.config->>'access_code'), '') IS NULL THEN
        RETURN 'unlocked';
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
        RETURN 'rate_limited';
    END IF;
    IF upper(btrim(COALESCE(p_access_code, ''))) <> upper(btrim(task.config->>'access_code')) THEN
        UPDATE public.test_access_attempts SET attempts = attempts + 1
        WHERE assessment_id = p_assessment_id AND student_id = auth.uid();
        RETURN 'incorrect';
    END IF;
    DELETE FROM public.test_access_attempts
    WHERE assessment_id = p_assessment_id AND student_id = auth.uid();
    INSERT INTO public.test_access_unlocks (assessment_id, student_id, session_id)
    VALUES (p_assessment_id, auth.uid(), sid)
    ON CONFLICT DO NOTHING;
    RETURN 'unlocked';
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
    ) THEN
        RAISE EXCEPTION 'Invalid missed-step breakdown';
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
END;
$$;
