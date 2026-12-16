-- Inspector needs a one-line summary, the raw attempt log (retries, 429s, headers) and the
-- rate-limit headroom per step; ARCHITECTURE §6 doesn't list them but UI_UX §3 requires them.
ALTER TABLE run_steps ADD COLUMN summary  text;
ALTER TABLE run_steps ADD COLUMN logs     jsonb;
ALTER TABLE run_steps ADD COLUMN headroom jsonb;
