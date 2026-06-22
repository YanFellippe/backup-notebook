"""Classificação de software: usuário vs deploy."""


def classificar_instalacao(software: dict) -> str:
    """
    Classifica um software como 'Usuário', 'Deploy' ou 'Indeterminado'
    baseado no install_path e uninstall_call.
    """
    path = (software.get("install_path") or "").lower().strip()
    uninstall = (software.get("uninstall_call") or "").lower().strip()

    # Instalação em perfil de usuário → provável instalação manual
    if path and ("\\users\\" in path or "\\appdata\\" in path):
        return "Usuário"

    # Instalação em diretórios de sistema → provável deploy
    if path and any(d in path for d in [
        "\\program files\\",
        "\\program files (x86)\\",
        "\\windows\\",
        "\\programdata\\",
    ]):
        return "Deploy"

    # MSI = típico de deploy automatizado
    if "msiexec" in uninstall:
        return "Deploy"

    # Sem path e sem uninstall → indeterminado
    if not path and not uninstall:
        return "Indeterminado"

    # Path existe mas não se encaixa nos padrões acima
    return "Indeterminado"


def processar_softwares(computer: dict, softwares: list) -> list:
    """
    Para cada software instalado em um computer, retorna um registro
    com os dados do computer + software + classificação.
    """
    registros = []
    for sw in softwares:
        version = sw.get("version") or {}
        program = version.get("program") or {}
        manufacturer = program.get("manufacturer") or {}

        registros.append({
            "computer_id":    computer["id"],
            "computer_name":  computer["name"],
            "last_logged_user": computer.get("last_logged_user", ""),
            "software_name":  program.get("name", ""),
            "software_version": version.get("version", ""),
            "manufacturer":   manufacturer.get("name", ""),
            "category":       program.get("category", ""),
            "license":        program.get("license", ""),
            "install_date":   sw.get("install_date", ""),
            "install_path":   sw.get("install_path", ""),
            "uninstall_call": sw.get("uninstall_call", ""),
            "classificacao":  classificar_instalacao(sw),
        })

    return registros
