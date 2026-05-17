#!/bin/bash

# Script para gestionar la infraestructura de Terraform
# Modalidades: clean, plan, apply

set -e  # Salir en caso de error

# Colores para output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Función para mostrar ayuda
show_help() {
    echo -e "${BLUE}Uso: $0 <modalidad> [argumentos]${NC}"
    echo ""
    echo -e "${YELLOW}Modalidades disponibles:${NC}"
    echo -e "  ${GREEN}clean${NC}                                    - Limpia metadata de Terraform y archivos .tfplan"
    echo -e "  ${GREEN}plan${NC} [VAR_FILE] [PLAN_FILE]              - Genera plan de Terraform"
    echo -e "  ${GREEN}apply${NC} [PLAN_FILE] [--verbose]            - Aplica plan de Terraform"
    echo ""
    echo -e "${YELLOW}Ejemplos:${NC}"
    echo "  $0 clean"
    echo "  $0 plan"
    echo "  $0 plan development.tfvars development.tfplan"
    echo "  $0 apply"
    echo "  $0 apply development.tfplan"
    echo "  $0 apply development.tfplan --verbose"
    echo ""
    echo -e "${YELLOW}Valores por defecto:${NC}"
    echo "  VAR_FILE:  dev.tfvars"
    echo "  PLAN_FILE: plan.tfplan"
}

# Función para limpiar metadata de Terraform
clean_terraform() {
    echo -e "${YELLOW}🧹 Iniciando limpieza de metadata de Terraform...${NC}"
    
    # Cambiar al directorio terraform
    cd "$(dirname "$0")/.." || {
        echo -e "${RED}❌ Error: No se pudo acceder al directorio terraform${NC}"
        exit 1
    }
    
    # Mostrar directorio actual
    echo -e "${BLUE}📁 Directorio actual: $(pwd)${NC}"
    
    # Limpiar archivos y directorios
    echo -e "${YELLOW}🗑️  Eliminando archivos de estado...${NC}"
    
    if [ -d ".terraform" ]; then
        rm -rf .terraform
        echo -e "${GREEN}✅ Eliminado directorio .terraform${NC}"
    else
        echo -e "${BLUE}ℹ️  Directorio .terraform no existe${NC}"
    fi
    
    if [ -f "terraform.tfstate" ]; then
        rm -f terraform.tfstate
        echo -e "${GREEN}✅ Eliminado terraform.tfstate${NC}"
    else
        echo -e "${BLUE}ℹ️  Archivo terraform.tfstate no existe${NC}"
    fi
    
    if [ -f "terraform.tfstate.backup" ]; then
        rm -f terraform.tfstate.backup
        echo -e "${GREEN}✅ Eliminado terraform.tfstate.backup${NC}"
    else
        echo -e "${BLUE}ℹ️  Archivo terraform.tfstate.backup no existe${NC}"
    fi
    
    if [ -f ".terraform.lock.hcl" ]; then
        rm -f .terraform.lock.hcl
        echo -e "${GREEN}✅ Eliminado .terraform.lock.hcl${NC}"
    else
        echo -e "${BLUE}ℹ️  Archivo .terraform.lock.hcl no existe${NC}"
    fi
    
    # Eliminar archivos .tfplan
    echo -e "${YELLOW}🗑️  Eliminando archivos de plan...${NC}"
    plan_files=$(find . -maxdepth 1 -name "*.tfplan" 2>/dev/null)
    if [ -n "$plan_files" ]; then
        for plan_file in $plan_files; do
            rm -f "$plan_file"
            echo -e "${GREEN}✅ Eliminado $(basename "$plan_file")${NC}"
        done
    else
        echo -e "${BLUE}ℹ️  No se encontraron archivos .tfplan${NC}"
    fi
    
    echo -e "${GREEN}🎉 Limpieza completada exitosamente${NC}"
}

# Función para generar plan de Terraform
plan_terraform() {
    local var_file="${1:-dev.tfvars}"
    local plan_file="${2:-plan.tfplan}"
    
    echo -e "${YELLOW}📋 Iniciando planificación de Terraform...${NC}"
    echo -e "${BLUE}📄 Archivo de variables: $var_file${NC}"
    echo -e "${BLUE}📄 Archivo de plan: $plan_file${NC}"
    
    # Cambiar al directorio terraform
    cd "$(dirname "$0")/.." || {
        echo -e "${RED}❌ Error: No se pudo acceder al directorio terraform${NC}"
        exit 1
    }
    
    # Mostrar directorio actual
    echo -e "${BLUE}📁 Directorio actual: $(pwd)${NC}"
    
    # Verificar que el archivo de variables existe
    if [ ! -f "environment/$var_file" ]; then
        echo -e "${RED}❌ Error: El archivo de variables 'environment/$var_file' no existe${NC}"
        exit 1
    fi

    # Grafana API auth — required for dashboard provisioning (v0.7.0+)
    # Always refresh to avoid stale tokens in long-lived shells.
    echo -e "${BLUE}🔑 Obtaining Grafana API token...${NC}"
    export GRAFANA_AUTH=$(az account get-access-token \
        --resource https://grafana.azure.com \
        --query accessToken -o tsv 2>/dev/null || true)
    if [ -z "$GRAFANA_AUTH" ]; then
        echo -e "${YELLOW}⚠️  Could not obtain Grafana token. Dashboard resources will fail.${NC}"
        echo -e "${YELLOW}   Run: az login first, or set GRAFANA_AUTH manually.${NC}"
    fi
    
    # Inicializar Terraform si es necesario
    if [ ! -d ".terraform" ]; then
        echo -e "${YELLOW}🔧 Inicializando Terraform...${NC}"
        terraform init -upgrade
    fi
    
    # Ejecutar terraform plan
    echo -e "${YELLOW}🔍 Generando plan de Terraform...${NC}"
    terraform init -upgrade
    terraform plan -var-file="environment/$var_file" -out="$plan_file" -compact-warnings
    
    echo -e "${GREEN}🎉 Plan generado exitosamente: $plan_file${NC}"
}

# Función para aplicar plan de Terraform
apply_terraform() {
    local plan_file="${1:-plan.tfplan}"
    local verbose_mode=false
    
    # Procesar argumentos para detectar --verbose
    for arg in "$@"; do
        case $arg in
            --verbose)
                verbose_mode=true
                shift
                ;;
        esac
    done
    
    echo -e "${YELLOW}🚀 Iniciando aplicación del plan de Terraform...${NC}"
    echo -e "${BLUE}📄 Archivo de plan: $plan_file${NC}"
    if [ "$verbose_mode" = true ]; then
        echo -e "${BLUE}🔍 Modo verbose: HABILITADO${NC}"
    fi
    
    # Cambiar al directorio terraform
    cd "$(dirname "$0")/.." || {
        echo -e "${RED}❌ Error: No se pudo acceder al directorio terraform${NC}"
        exit 1
    }
    
    # Mostrar directorio actual
    echo -e "${BLUE}📁 Directorio actual: $(pwd)${NC}"

    # Grafana API auth — required for dashboard provisioning (v0.7.0+)
    # Grafana API auth — required for dashboard provisioning (v0.7.0+)
    # Always refresh to avoid stale tokens in long-lived shells.
    echo -e "${BLUE}🔑 Obtaining Grafana API token...${NC}"
    export GRAFANA_AUTH=$(az account get-access-token \
        --resource https://grafana.azure.com \
        --query accessToken -o tsv 2>/dev/null || true)
    if [ -z "$GRAFANA_AUTH" ]; then
        echo -e "${YELLOW}⚠️  Could not obtain Grafana token. Dashboard resources will fail.${NC}"
        echo -e "${YELLOW}   Run: az login first, or set GRAFANA_AUTH manually.${NC}"
    fi
    
    # Verificar que el archivo de plan existe
    if [ ! -f "$plan_file" ]; then
        echo -e "${RED}❌ Error: El archivo de plan '$plan_file' no existe${NC}"
        echo -e "${YELLOW}💡 Sugerencia: Ejecuta primero '$0 plan' para generar el plan${NC}"
        exit 1
    fi
    
    # Confirmar antes de aplicar
    echo -e "${YELLOW}⚠️  ¿Estás seguro de que quieres aplicar este plan? (y/N)${NC}"
    read -r confirmation
    case $confirmation in
        [yY]|[yY][eE][sS])
            echo -e "${YELLOW}✨ Aplicando plan de Terraform...${NC}"
            if [ "$verbose_mode" = true ]; then
                echo -e "${BLUE}🔍 Ejecutando con logs verbose...${NC}"
                TF_LOG=DEBUG terraform apply "$plan_file"
            else
                terraform apply "$plan_file"
            fi
            echo -e "${GREEN}🎉 Plan aplicado exitosamente${NC}"
            ;;
        *)
            echo -e "${BLUE}❌ Operación cancelada por el usuario${NC}"
            exit 0
            ;;
    esac
}

# Función principal
main() {
    # Verificar que se proporcionó al menos un argumento
    if [ $# -eq 0 ]; then
        echo -e "${RED}❌ Error: No se especificó modalidad${NC}"
        show_help
        exit 1
    fi
    
    # Procesar modalidad
    case "$1" in
        clean)
            clean_terraform
            ;;
        plan)
            plan_terraform "$2" "$3"
            ;;
        apply)
            # Pasar todos los argumentos excepto el primero a apply_terraform
            shift
            apply_terraform "$@"
            ;;
        help|--help|-h)
            show_help
            ;;
        *)
            echo -e "${RED}❌ Error: Modalidad '$1' no reconocida${NC}"
            show_help
            exit 1
            ;;
    esac
}

# Ejecutar función principal con todos los argumentos
main "$@"