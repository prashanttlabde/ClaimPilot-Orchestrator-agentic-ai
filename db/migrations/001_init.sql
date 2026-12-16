-- ClaimPilot initial schema (ARCHITECTURE §6). Plain SQL, no ORM, so every query
-- can be read and explained in the interview.

CREATE TABLE customers (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  name          text NOT NULL,
  email_masked  text NOT NULL,   -- only masked contact data is ever stored
  phone_masked  text NOT NULL,
  city          text NOT NULL
);

CREATE TABLE policies (
  id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  policy_no           text UNIQUE NOT NULL,
  product             text NOT NULL,           -- matches policy_clauses.product
  holder_name         text NOT NULL,
  sum_insured         numeric(12,2) NOT NULL,  -- IDV for motor
  start_date          date NOT NULL,
  end_date            date NOT NULL,
  waiting_period_days int  NOT NULL DEFAULT 0,
  deductible          numeric(12,2) NOT NULL DEFAULT 0,
  status              text NOT NULL CHECK (status IN ('active','expired','cancelled')),
  customer_id         bigint NOT NULL REFERENCES customers(id)
);

CREATE TABLE policy_clauses (
  id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  product    text NOT NULL,
  clause_no  text NOT NULL,
  title      text NOT NULL,
  body       text NOT NULL,
  tsv        tsvector,
  UNIQUE (product, clause_no)
);
CREATE INDEX policy_clauses_tsv_idx ON policy_clauses USING gin (tsv);

-- Keep tsv in sync: title weighted higher (A) than body (B) so a title match ranks first.
CREATE FUNCTION policy_clauses_tsv_update() RETURNS trigger AS $$
BEGIN
  NEW.tsv := setweight(to_tsvector('english', coalesce(NEW.title, '')), 'A')
          || setweight(to_tsvector('english', coalesce(NEW.body,  '')), 'B');
  RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER policy_clauses_tsv_trg
  BEFORE INSERT OR UPDATE OF title, body ON policy_clauses
  FOR EACH ROW EXECUTE FUNCTION policy_clauses_tsv_update();

CREATE TABLE claims (
  id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  claim_no        text UNIQUE NOT NULL,
  policy_id       bigint NOT NULL REFERENCES policies(id),
  type            text NOT NULL,
  incident_date   date NOT NULL,
  amount_claimed  numeric(12,2) NOT NULL,
  status          text NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX claims_policy_idx ON claims (policy_id, incident_date);

CREATE TABLE runs (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  scenario        text NOT NULL,
  intent          text,
  status          text NOT NULL DEFAULT 'created',
  state           jsonb NOT NULL DEFAULT '{}',
  plan            jsonb NOT NULL DEFAULT '[]',
  is_recording    boolean NOT NULL DEFAULT false,
  total_tokens    int NOT NULL DEFAULT 0,
  total_cost_usd  numeric(12,6) NOT NULL DEFAULT 0,
  created_at      timestamptz NOT NULL DEFAULT now(),
  completed_at    timestamptz
);

CREATE TABLE documents (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  run_id          uuid REFERENCES runs(id) ON DELETE CASCADE,
  filename        text NOT NULL,
  mime            text NOT NULL,
  bytes           bytea NOT NULL,
  sha256          text NOT NULL,
  pages           int NOT NULL DEFAULT 1,
  text_extracted  text
);

CREATE TABLE run_steps (
  id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  run_id             uuid NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  node_id            text NOT NULL,
  agent              text NOT NULL,
  model              text,
  prompt_version     text,              -- rule 7: prompt file version is stored per step
  status             text NOT NULL,
  input              jsonb,
  output             jsonb,
  prompt_tokens      int NOT NULL DEFAULT 0,
  completion_tokens  int NOT NULL DEFAULT 0,
  latency_ms         int NOT NULL DEFAULT 0,
  cost_usd           numeric(12,6) NOT NULL DEFAULT 0,
  fallback_used      boolean NOT NULL DEFAULT false,
  error              text,
  started_at         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX run_steps_run_idx ON run_steps (run_id, id);

CREATE TABLE decisions (
  id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  run_id             uuid NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  officer            text NOT NULL,
  ai_recommendation  text NOT NULL,
  action             text NOT NULL CHECK (action IN ('approve','reject','request_info')),
  note               text,
  overridden         boolean NOT NULL DEFAULT false,
  created_at         timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE model_usage (
  model     text NOT NULL,
  day       date NOT NULL,
  requests  int  NOT NULL DEFAULT 0,
  tokens    int  NOT NULL DEFAULT 0,
  PRIMARY KEY (model, day)
);

CREATE TABLE eval_cases (
  id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  name      text UNIQUE NOT NULL,
  scenario  text NOT NULL,
  input     jsonb NOT NULL,
  expected  jsonb NOT NULL
);

CREATE TABLE eval_results (
  id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  eval_run_id  uuid NOT NULL,
  case_id      bigint NOT NULL REFERENCES eval_cases(id),
  passed       boolean NOT NULL,
  scores       jsonb NOT NULL DEFAULT '{}',
  tokens       int NOT NULL DEFAULT 0,
  latency_ms   int NOT NULL DEFAULT 0,
  created_at   timestamptz NOT NULL DEFAULT now()  -- for "pass rate over time" (UI_UX §6)
);
