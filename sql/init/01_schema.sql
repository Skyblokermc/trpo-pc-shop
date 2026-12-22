BEGIN;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE SCHEMA gotham;
SET LOCAL search_path TO gotham, public;
CREATE TABLE incident_statuses ( code varchar(32) PRIMARY KEY, title varchar(100) NOT NULL UNIQUE, sort_order smallint NOT NULL UNIQUE );
CREATE TABLE danger_levels ( code varchar(32) PRIMARY KEY, title varchar(100) NOT NULL UNIQUE, weight smallint NOT NULL CHECK (weight > 0), sort_order smallint NOT NULL UNIQUE );
CREATE TABLE accounts (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), email varchar(320) NOT NULL UNIQUE CHECK (email = lower(email)), password_hash text NOT NULL, full_name varchar(200) NOT NULL CHECK (btrim(full_name) <> ''), role varchar(16) NOT NULL CHECK (role IN ('USER', 'OPERATOR', 'ADMIN')), email_confirmed boolean NOT NULL DEFAULT false, is_logged_in boolean NOT NULL DEFAULT false, is_blocked boolean NOT NULL DEFAULT false, created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now() );
CREATE TABLE heroes (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), name varchar(100) NOT NULL UNIQUE CHECK (btrim(name) <> ''), is_available boolean NOT NULL DEFAULT true, created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now() );
CREATE TABLE specializations (
 id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY, name varchar(100) NOT NULL CHECK (btrim(name) <> '') );
CREATE UNIQUE INDEX specializations_name_idx ON specializations (lower(name));
CREATE TABLE hero_specializations ( hero_id uuid NOT NULL REFERENCES heroes (id) ON DELETE CASCADE, specialization_id integer NOT NULL REFERENCES specializations (id), position integer NOT NULL CHECK (position > 0), PRIMARY KEY (hero_id, specialization_id), UNIQUE (hero_id, position) );
CREATE TABLE incidents (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), title varchar(200) NOT NULL CHECK (btrim(title) <> ''), description text NOT NULL CHECK (btrim(description) <> ''), district varchar(100) NOT NULL CHECK (btrim(district) <> ''), danger_level_code varchar(32) NOT NULL REFERENCES danger_levels (code), status_code varchar(32) NOT NULL DEFAULT 'NEW' REFERENCES incident_statuses (code), created_by uuid NOT NULL REFERENCES accounts (id) ON DELETE RESTRICT, resolved_at timestamptz, created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now(), CONSTRAINT incidents_resolved_at_chk CHECK ((status_code = 'RESOLVED') = (resolved_at IS NOT NULL)) );
CREATE TABLE responses (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), incident_id uuid NOT NULL REFERENCES incidents (id) ON DELETE CASCADE, hero_id uuid NOT NULL REFERENCES heroes (id) ON DELETE RESTRICT, result varchar(16) NOT NULL DEFAULT 'IN_PROGRESS' CHECK (result IN ('IN_PROGRESS', 'SUCCESS', 'FAILED')), report text, assigned_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz, created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now(), CONSTRAINT responses_incident_hero_uq UNIQUE (incident_id, hero_id), CONSTRAINT responses_finished_at_chk CHECK ((result = 'IN_PROGRESS') = (finished_at IS NULL)) );
CREATE INDEX incidents_status_idx ON incidents (status_code);
CREATE INDEX incidents_danger_level_idx ON incidents (danger_level_code);
CREATE INDEX incidents_created_by_idx ON incidents (created_by);
CREATE INDEX responses_hero_idx ON responses (hero_id);
CREATE FUNCTION set_updated_at() RETURNS trigger AS $$ BEGIN NEW.updated_at := now();
RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER accounts_updated_at BEFORE UPDATE ON accounts FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER heroes_updated_at BEFORE UPDATE ON heroes FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER incidents_updated_at BEFORE UPDATE ON incidents FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER responses_updated_at BEFORE UPDATE ON responses FOR EACH ROW EXECUTE FUNCTION set_updated_at();
COMMIT;
