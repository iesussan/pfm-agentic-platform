#!/usr/bin/env bash
# =============================================================================
# infra-deploy.sh — Wrapper for terraform clean / plan / apply
# =============================================================================
#
# Usage:
#   ./infra-deploy.sh clean
#   ./infra-deploy.sh plan  [VAR_FILE] [PLAN_FILE]
#   ./infra-deploy.sh apply [PLAN_FILE] [--verbose]
#
# Defaults:
#   VAR_FILE  = dev.tfvars  (resolved against ../environment/<VAR_FILE>)
#   PLAN_FILE = plan.tfplan
#
# The wrapper:
#   - Auto-detects environment from VAR_FILE name and uses the matching backend.hcl
#   - Confirms before apply (y/N)
#   - Supports --verbose for TF_LOG=DEBUG output during apply
# =============================================================================

set -euo pipefail

RED='\033[0;31m'; GRN='\033[0;32m'; YEL='\033[1;33m'; BLU='\033[0;34m'; NC='\033[0m'
log()  { echo -e "${BLU}▸${NC} $*"; }
ok()   { echo -e "${GRN}✓${NC} $*"; }
warn() { echo -e "${YEL}⚠${NC} $*"; }
err()  { echo -e "${RED}✗${NC} $*" >&2; }

show_help() {
  sed -n '2,18p' "$0"
}

cd_to_infra() {
  cd "$(dirname "$0")/.." || { err "Cannot cd to infra/"; exit 1; }
}

# -----------------------------------------------------------------------------
clean_terraform() {
  cd_to_infra
  log "Cleaning Terraform metadata in $(pwd)..."

  rm -rf .terraform .terraform.lock.hcl
  rm -f terraform.tfstate terraform.tfstate.backup
  find . -maxdepth 1 -name "*.tfplan" -delete
  ok "Done"
}

# -----------------------------------------------------------------------------
plan_terraform() {
  local var_file="${1:-dev.tfvars}"
  local plan_file="${2:-plan.tfplan}"

  cd_to_infra

  if [[ ! -f "environment/$var_file" ]]; then
    err "Variable file not found: environment/$var_file"
    exit 1
  fi

  # Auto-detect environment from var_file name (e.g. dev.tfvars → dev)
  local env_name="${var_file%.tfvars}"
  local backend_file="backend/${env_name}.backend.hcl"
  if [[ ! -f "$backend_file" ]]; then
    err "Backend config not found: $backend_file"
    exit 1
  fi

  log "Plan: env=$env_name | var-file=environment/$var_file | backend=$backend_file | out=$plan_file"

  terraform init -backend-config="$backend_file" -upgrade
  terraform validate
  terraform plan -var-file="environment/$var_file" -out="$plan_file" -compact-warnings

  ok "Plan saved: $plan_file"
}

# -----------------------------------------------------------------------------
apply_terraform() {
  local plan_file="${1:-plan.tfplan}"
  local verbose=false
  shift || true
  for arg in "$@"; do
    [[ "$arg" == "--verbose" ]] && verbose=true
  done

  cd_to_infra

  if [[ ! -f "$plan_file" ]]; then
    err "Plan file not found: $plan_file"
    err "Run: $0 plan <env>.tfvars first"
    exit 1
  fi

  warn "About to apply: $plan_file"
  read -r -p "Continue? (y/N) " ans
  case "$ans" in
    y|Y|yes|YES) ;;
    *)
      log "Cancelled"
      exit 0
      ;;
  esac

  if [[ "$verbose" == true ]]; then
    log "Verbose mode: TF_LOG=DEBUG"
    TF_LOG=DEBUG terraform apply "$plan_file"
  else
    terraform apply "$plan_file"
  fi
  ok "Applied"
}

# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------
if [[ $# -eq 0 ]]; then
  show_help
  exit 1
fi

cmd="$1"; shift || true
case "$cmd" in
  clean)         clean_terraform ;;
  plan)          plan_terraform "$@" ;;
  apply)         apply_terraform "$@" ;;
  -h|--help|help) show_help ;;
  *)
    err "Unknown command: $cmd"
    show_help
    exit 1
    ;;
esac
