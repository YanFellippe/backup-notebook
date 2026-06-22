#!/usr/bin/env bash

INPUT_FILE="printers2.csv"
OUTPUT_FILE="printers_with_names.csv"

READ_COMMUNITY="public"
HOSTNAME_OID="1.3.6.1.2.1.1.5.0"

echo "IP Address;Serial Number;Model;Name" > "$OUTPUT_FILE"

tail -n +2 "$INPUT_FILE" | while IFS=';' read -r IP SERIAL MODEL
do
    # Remove CR caso o CSV tenha vindo do Windows
    IP=$(echo "$IP" | tr -d '\r')
    SERIAL=$(echo "$SERIAL" | tr -d '\r')
    MODEL=$(echo "$MODEL" | tr -d '\r')

    echo "Consultando $IP..."

    # Opcional: teste de conectividade
    if ! ping -c 1 -W 2 "$IP" >/dev/null 2>&1
    then
        echo "$IP;$SERIAL;$MODEL;OFFLINE" >> "$OUTPUT_FILE"
        continue
    fi

    NAME=$(snmpget \
        -v2c \
        -c "$READ_COMMUNITY" \
        -Oqv \
        "$IP" \
        "$HOSTNAME_OID" 2>/dev/null | tr -d '"')

    if [ -z "$NAME" ]
    then
        NAME="ERRO_SNMP"
    fi

    echo "$IP;$SERIAL;$MODEL;$NAME" >> "$OUTPUT_FILE"
done

echo ""
echo "Consulta finalizada."
echo "Arquivo gerado: $OUTPUT_FILE"