#!/usr/bin/env bash
# Navegador Interativo de S3
# Criado por Vitor Moreira dos Santos

SSO_SESSION_NAME="aws_dpsp"
CYAN='\033[0;36m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'
RED='\033[0;31m'; GRAY='\033[0;90m'; DARKCYAN='\033[0;96m'
WHITE='\033[1;37m'; NC='\033[0m'

if ! command -v aws &> /dev/null; then
    echo -e "${RED}ERRO: AWS CLI nao encontrado${NC}"; exit 1
fi

echo -e "${CYAN}============================================${NC}"
echo -e "${CYAN} Navegador Interativo de S3${NC}"
echo -e "${CYAN}============================================${NC}"
echo ""
echo -e "${YELLOW}Selecione a regiao AWS:${NC}"
echo ""
echo -e "  ${WHITE}1. sa-east-1 - Sao Paulo [recomendado]${NC}"
echo -e "  ${WHITE}2. us-east-1 - N. Virginia${NC}"
echo -e "  ${WHITE}3. us-east-2 - Ohio${NC}"
echo -e "  ${WHITE}4. us-west-2 - Oregon${NC}"
echo -e "  ${WHITE}5. eu-west-1 - Irlanda${NC}"
echo -e "  ${WHITE}6. eu-central-1 - Frankfurt${NC}"
echo -e "  ${GRAY}0. Digitar outra${NC}"
echo ""
read -rp "Regiao [1]: " RCHOICE
case "${RCHOICE:-1}" in
    1) SEL_REG="sa-east-1" ;;
    2) SEL_REG="us-east-1" ;;
    3) SEL_REG="us-east-2" ;;
    4) SEL_REG="us-west-2" ;;
    5) SEL_REG="eu-west-1" ;;
    6) SEL_REG="eu-central-1" ;;
    0) read -rp "Digite a regiao: " SEL_REG ;;
    *) SEL_REG="sa-east-1" ;;
esac
export AWS_DEFAULT_REGION="$SEL_REG"
echo -e "${GREEN}Regiao: ${SEL_REG}${NC}"
echo ""

echo -e "${YELLOW}Selecione o perfil AWS:${NC}"
echo ""
PROFS=()
if [ -f "$HOME/.aws/config" ]; then
    while IFS= read -r line; do
        if echo "$line" | grep -q '^\[profile '; then
            PN=$(echo "$line" | sed 's/\[profile //' | sed 's/\]//')
            PROFS+=("$PN")
        fi
    done < "$HOME/.aws/config"
fi
if [ ${#PROFS[@]} -eq 0 ]; then
    echo -e "${RED}Nenhum perfil encontrado${NC}"; exit 1
fi
for i in "${!PROFS[@]}"; do
    echo -e "  ${WHITE}$((i+1)). ${PROFS[$i]}${NC}"
done
echo ""
read -rp "Perfil: " PCH
if echo "$PCH" | grep -qE '^[0-9]+$'; then
    PI=$((PCH-1))
    if [ "$PI" -ge 0 ] && [ "$PI" -lt ${#PROFS[@]} ]; then
        SEL_PROF="${PROFS[$PI]}"
    else
        echo -e "${RED}Invalido${NC}"; exit 1
    fi
else
    SEL_PROF="$PCH"
fi
export AWS_PROFILE="$SEL_PROF"
echo -e "${GREEN}Perfil: ${SEL_PROF}${NC}"
echo ""

echo "Verificando SSO..."
SOK=false
if ID=$(aws sts get-caller-identity --output json 2>/dev/null); then
    AC=$(echo "$ID" | grep -o '"Account": "[^"]*"' | cut -d'"' -f4)
    if [ -n "$AC" ]; then SOK=true; fi
fi
if [ "$SOK" = false ]; then
    echo -e "${YELLOW}Abrindo login SSO...${NC}"
    aws sso login --sso-session "$SSO_SESSION_NAME"
    if ID=$(aws sts get-caller-identity --output json 2>/dev/null); then
        AC=$(echo "$ID" | grep -o '"Account": "[^"]*"' | cut -d'"' -f4)
        if [ -n "$AC" ]; then SOK=true; fi
    fi
    if [ "$SOK" = false ]; then
        echo -e "${RED}Falha na autenticacao${NC}"; exit 1
    fi
fi
echo -e "${GREEN}Conta: ${AC}${NC}"
echo ""

fmtsz() {
    local B=$1
    if [ "$B" -ge 1073741824 ]; then echo "$((B/1073741824)) GB"
    elif [ "$B" -ge 1048576 ]; then echo "$((B/1048576)) MB"
    elif [ "$B" -ge 1024 ]; then echo "$((B/1024)) KB"
    else echo "${B} B"; fi
}

dodl() {
    local SP="$1"
    local TS
    TS=$(date +"%Y%m%d_%H%M%S")
    local SN
    SN=$(echo "$SP" | sed 's|s3://||' | tr '/\\:*?<>' '_' | sed 's|_$||')
    local TD="s3dl_${SN}_${TS}"
    local OF="s3dl_${SN}_${TS}.tar.gz"
    echo ""
    echo -e "${CYAN}Download: ${SP}${NC}"
    local BN
    BN=$(echo "$SP" | sed 's|s3://||' | cut -d'/' -f1)
    local PX
    PX=$(echo "$SP" | sed "s|s3://${BN}/||")
    local OC
    OC=$(aws s3api list-objects-v2 --bucket "$BN" --prefix "$PX" --query "length(Contents[])" --output text 2>/dev/null || echo "0")
    if [ "$OC" = "None" ] || [ "$OC" = "0" ]; then
        echo -e "${RED}Nenhum objeto${NC}"; return
    fi
    echo -e "${GREEN}Objetos: ${OC}${NC}"
    echo "Baixando..."
    mkdir -p "$TD"
    aws s3 sync "$SP" "./$TD/" --only-show-errors
    local DLC
    DLC=$(find "./$TD" -type f | wc -l)
    echo -e "${GREEN}Baixados: ${DLC}${NC}"
    if [ "$DLC" -eq 0 ]; then rm -rf "$TD"; return; fi
    echo "Compactando..."
    tar -czf "$OF" -C "$TD" .
    local SZ
    SZ=$(du -h "$OF" | cut -f1)
    echo -e "${GREEN}Arquivo: ${OF} ${SZ}${NC}"
    read -rp "Remover temp? s/n: " CL
    if [ "$CL" = "s" ] || [ "$CL" = "S" ]; then rm -rf "$TD"; fi
    echo -e "${CYAN}Concluido: ${OF}${NC}"
}

echo -e "${CYAN}============================================${NC}"
echo -e "${CYAN} Navegador S3${NC}"
echo -e "${CYAN}============================================${NC}"
echo ""
echo -e "${GRAY}Carregando buckets...${NC}"
BKS=()
while IFS= read -r line; do
    BK=$(echo "$line" | awk '{print $3}')
    if [ -n "$BK" ]; then BKS+=("$BK"); fi
done <<< "$(aws s3 ls 2>&1)"
if [ ${#BKS[@]} -eq 0 ]; then
    echo -e "${RED}Nenhum bucket${NC}"; exit 1
fi

CP=""
NL="buckets"

while true; do
    if [ "$NL" = "buckets" ]; then
        echo ""
        echo -e "${YELLOW}--- BUCKETS ---${NC}"
        for i in "${!BKS[@]}"; do
            echo -e "  ${WHITE}$((i+1)). ${BKS[$i]}${NC}"
        done
        echo -e "  ${GRAY}0. Sair${NC}"
        read -rp "Bucket: " CH
        if [ "$CH" = "0" ]; then
            echo -e "${DARKCYAN}Criado por Vitor Moreira dos Santos${NC}"; exit 0
        fi
        if echo "$CH" | grep -qE '^[0-9]+$'; then
            IX=$((CH-1))
            if [ "$IX" -ge 0 ] && [ "$IX" -lt ${#BKS[@]} ]; then
                CP="s3://${BKS[$IX]}/"
                NL="browsing"
            else echo -e "${RED}Invalido${NC}"; fi
        fi

    elif [ "$NL" = "browsing" ]; then
        echo ""
        echo -e "${YELLOW}--- ${CP} ---${NC}"
        echo -e "${GRAY}Carregando...${NC}"
        FDS=()
        FNS=()
        FSS=()
        while IFS= read -r line; do
            line=$(echo "$line" | sed 's/^[[:space:]]*//' | sed 's/[[:space:]]*$//')
            if echo "$line" | grep -q '^PRE '; then
                FD=$(echo "$line" | sed 's/^PRE //')
                FDS+=("$FD")
            elif echo "$line" | grep -qE '^[0-9]{4}-'; then
                FS=$(echo "$line" | awk '{print $3}')
                FN=$(echo "$line" | awk '{$1=$2=$3=""; sub(/^[[:space:]]+/,""); print}')
                if [ -n "$FN" ] && [ -n "$FS" ]; then
                    FSS+=("$FS"); FNS+=("$FN")
                fi
            fi
        done <<< "$(aws s3 ls "$CP" 2>&1)"

        OTS=()
        ONS=()
        OI=1
        for fd in "${FDS[@]}"; do
            echo -e "  ${CYAN}${OI}. [PASTA] ${fd}${NC}"
            OTS+=("folder"); ONS+=("$fd"); OI=$((OI+1))
        done
        FC=${#FNS[@]}
        SF=$FC
        if [ "$SF" -gt 50 ]; then SF=50; fi
        for ((j=0; j<SF; j++)); do
            SS=$(fmtsz "${FSS[$j]}")
            echo -e "  ${WHITE}${OI}. [ARQ] ${FNS[$j]} - ${SS}${NC}"
            OTS+=("file"); ONS+=("${FNS[$j]}"); OI=$((OI+1))
        done
        if [ "$FC" -gt 50 ]; then echo -e "  ${GRAY}... +$((FC-50)) arquivos${NC}"; fi
        TO=${#OTS[@]}
        if [ "$TO" -eq 0 ]; then echo -e "  ${GRAY}vazio${NC}"; fi
        echo ""
        echo -e "  ${GREEN}D. BAIXAR pasta inteira${NC}"
        echo -e "  ${GRAY}V. Voltar | B. Buckets | 0. Sair${NC}"
        read -rp "Escolha: " CH
        CU=$(echo "$CH" | tr '[:lower:]' '[:upper:]')
        if [ "$CU" = "0" ]; then
            echo -e "${DARKCYAN}Criado por Vitor Moreira dos Santos${NC}"; exit 0
        elif [ "$CU" = "D" ]; then
            dodl "$CP"
        elif [ "$CU" = "V" ]; then
            TM=$(echo "$CP" | sed 's|/$||')
            PT=$(echo "$TM" | tr '/' '\n' | wc -l)
            if [ "$PT" -le 3 ]; then NL="buckets"
            else CP=$(echo "$TM" | sed 's|/[^/]*$||')/; fi
        elif [ "$CU" = "B" ]; then
            NL="buckets"
        elif echo "$CH" | grep -qE '^[0-9]+$'; then
            IX=$((CH-1))
            if [ "$IX" -ge 0 ] && [ "$IX" -lt "$TO" ]; then
                ST="${OTS[$IX]}"
                SNN="${ONS[$IX]}"
                if [ "$ST" = "folder" ]; then
                    CP="${CP}${SNN}"
                else
                    echo -e "${WHITE}Arquivo: ${CP}${SNN}${NC}"
                    read -rp "Baixar? s/n: " DL
                    if [ "$DL" = "s" ] || [ "$DL" = "S" ]; then
                        aws s3 cp "${CP}${SNN}" "./${SNN}" --only-show-errors
                        echo -e "${GREEN}Salvo: ./${SNN}${NC}"
                    fi
                fi
            else echo -e "${RED}Invalido${NC}"; fi
        fi
    fi
done