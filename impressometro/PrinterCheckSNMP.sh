#!/bin/bash

INPUT_FILE="printers.csv"
OUTPUT_FILE="printers_result.csv"

READ_COMMUNITY="public"

HOSTNAME_OID="1.3.6.1.2.1.1.5.0"

echo "IP,NAME,STATUS" > "$OUTPUT_FILE"

tail -n +2 "$INPUT_FILE" | while IFS=';' read -r IP NAME
do

    echo "=================================="
    echo "Consultando: $IP"
    echo "Esperado: $NAME"
    echo "=================================="


    # Testa comunicação SNMP
    CURRENT_NAME=$(snmpget \
        -v2c \
        -c "$READ_COMMUNITY" \
        -Ovq \
        -t 8 \
        -r 3 \
        "$IP" \
        "$HOSTNAME_OID" 2>/dev/null)


    if [ -z "$CURRENT_NAME" ]
    then
        echo "$IP,$NAME,FALHA - Sem comunicação SNMP" >> "$OUTPUT_FILE"
        continue
    fi


    echo "Hostname encontrado: $CURRENT_NAME"


    # Remove domínio se existir
    CURRENT_NAME=$(echo "$CURRENT_NAME" | cut -d'.' -f1)


    if [ "$CURRENT_NAME" = "$NAME" ]
    then
        STATUS="SUCESSO - Nome confirmado"
    else
        STATUS="DIVERGENTE - Atual: $CURRENT_NAME"
    fi


    echo "$IP,$NAME,$STATUS" >> "$OUTPUT_FILE"


done


echo ""
echo "Processo finalizado."
echo "Arquivo gerado: $OUTPUT_FILE"
