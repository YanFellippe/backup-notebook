#!/bin/bash

INPUT_FILE="printers2.csv"
OUTPUT_FILE="resultado.csv"

READ_COMMUNITY="public"
WRITE_COMMUNITY="AGUv13w"

HOSTNAME_OID="1.3.6.1.2.1.1.5.0"

# Printer-MIB reset
REBOOT_OID="1.3.6.1.2.1.43.5.1.1.3.1"

REBOOT_WAIT=45

echo "IP,HostnameAntigo,HostnameNovo,Status,Motivo" > "$OUTPUT_FILE"

tail -n +2 "$INPUT_FILE" | while IFS=, read -r IP HOSTNAME
do

    echo ""
    echo "=================================="
    echo "Processando $IP"
    echo "Novo hostname: $HOSTNAME"
    echo "=================================="

    if ! ping -c 1 -W 2 "$IP" > /dev/null 2>&1
    then
        echo "$IP,,$HOSTNAME,FALHA,Host inacessível" >> "$OUTPUT_FILE"
        continue
    fi

    CURRENT_NAME=$(snmpget \
        -v2c \
        -c "$READ_COMMUNITY" \
        -Ovqv \
        "$IP" \
        "$HOSTNAME_OID" 2>/dev/null)

    if [ -z "$CURRENT_NAME" ]
    then
        echo "$IP,,$HOSTNAME,FALHA,Falha leitura hostname" >> "$OUTPUT_FILE"
        continue
    fi

    echo "Hostname atual: $CURRENT_NAME"

    snmpset \
        -v2c \
        -c "$WRITE_COMMUNITY" \
        "$IP" \
        "$HOSTNAME_OID" \
        s \
        "$HOSTNAME" >/dev/null 2>&1

    if [ $? -ne 0 ]
    then
        echo "$IP,$CURRENT_NAME,$HOSTNAME,FALHA,Erro SNMP SET hostname" >> "$OUTPUT_FILE"
        continue
    fi

    echo "Hostname alterado"

    snmpset \
        -v2c \
        -c "$WRITE_COMMUNITY" \
        "$IP" \
        "$REBOOT_OID" \
        i \
        4 >/dev/null 2>&1

    echo "Reinicialização enviada"

    sleep "$REBOOT_WAIT"

    RETORNOU=0

    for i in {1..20}
    do
        if ping -c 1 -W 2 "$IP" > /dev/null 2>&1
        then
            RETORNOU=1
            break
        fi

        sleep 5
    done

    if [ "$RETORNOU" -eq 0 ]
    then
        echo "$IP,$CURRENT_NAME,$HOSTNAME,FALHA,Não retornou após reboot" >> "$OUTPUT_FILE"
        continue
    fi

    NEW_NAME=$(snmpget \
        -v2c \
        -c "$READ_COMMUNITY" \
        -Ovqv \
        "$IP" \
        "$HOSTNAME_OID" 2>/dev/null)

    if [ "$NEW_NAME" = "$HOSTNAME" ]
    then
        echo "$IP,$CURRENT_NAME,$HOSTNAME,SUCESSO,Hostname validado" >> "$OUTPUT_FILE"
    else
        echo "$IP,$CURRENT_NAME,$HOSTNAME,FALHA,Hostname não persistiu" >> "$OUTPUT_FILE"
    fi

done

echo ""
echo "Finalizado."
echo "Relatório: $OUTPUT_FILE"