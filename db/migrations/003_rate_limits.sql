-- Fixed-window counters for the public demo (per-IP run limit, PIN-failure throttle).
-- ip_hash is a salted SHA-256 prefix, never the raw address.
CREATE TABLE rate_limits (
  kind          text        NOT NULL,
  ip_hash       text        NOT NULL,
  window_start  timestamptz NOT NULL,
  count         int         NOT NULL DEFAULT 0,
  PRIMARY KEY (kind, ip_hash, window_start)
);
