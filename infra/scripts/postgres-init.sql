-- =============================================================================
-- postgres-init.sql — Inicialización local de Postgres
-- =============================================================================
-- Ejecutado UNA SOLA VEZ por el contenedor postgres:17-alpine al primer arranque
-- (vía /docker-entrypoint-initdb.d/). Crea extensiones requeridas por miluca.
-- En Azure Postgres Flex, estas extensiones se habilitan vía Terraform.
-- =============================================================================

-- Para búsqueda fuzzy de comercios (gestion-pdfs, analisis)
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- Para CITEXT (case-insensitive emails en tabla users)
CREATE EXTENSION IF NOT EXISTS citext;

-- Para gen_random_uuid() (UUIDs en PKs)
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- Setting placeholder app.user_id (RLS sessions lo usa via current_setting)
-- Las policies RLS individuales se aplican por feature (auth-oauth, gestion-pdfs, etc.)

SELECT 'miluca local Postgres ready' AS status;
