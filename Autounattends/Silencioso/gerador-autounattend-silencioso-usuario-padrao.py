#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Gerador de autounattend.xml - Windows 10 pt-BR (usuário padrão)

Principais pontos desta versão:
  * Recovery pode ser criada DEPOIS do Windows, na etapa specialize
    (RunSynchronous): diminui (shrink) o volume C: e cria a partição
    Recovery logo em seguida, já com o WinRE configurado.
  * Cada RunSynchronousCommand respeita o limite de 259 caracteres do <Path>.
  * Senhas lidas sem eco, com confirmação; validação de nomes.
  * Conta Administrador opcional (recomendada) para não ficar sem admin.
  * Limpeza do unattend.xml em C:\\Windows\\Panther no primeiro logon.
"""

import getpass
import os
import random
import re
import string
import sys
import xml.etree.ElementTree as ET
from datetime import datetime
from xml.dom import minidom

# ----------------------------------------------------------------------------
# Constantes
# ----------------------------------------------------------------------------
MAX_PATH_RUNSYNC = 259          # limite do campo <Path> do RunSynchronousCommand
RECOVERY_GUID = "de94bba4-06d1-4d40-a16a-bfd50179d6ac"
RECOVERY_LETTER = "Z"           # letra TEMPORÁRIA (removida no final)
TIMEZONE_PADRAO = "E. South America Standard Time"   # Horário de Brasília (UTC-3)
RECOVERY_MB_MIN = {"x86": 350, "amd64": 380}         # mínimo/padrão da Recovery (MB)
LONG_PATHS_PADRAO = True            # habilitar caminhos longos (>260 caracteres)
NO_PWD_EXPIRY_PADRAO = True         # desativar expiração de senha das contas locais
PREVENT_ENCRYPTION_PADRAO = True    # impedir criptografia automática (BitLocker)
TMP = r"C:\Windows\Temp"
SCRIPTS_DIR = r"C:\Windows\Setup\Scripts"

EDITIONS = {
    "1": ("Windows 10 Home", "TX9XD-98N7V-6WMQ6-BX7FG-H8Q99"),
    "2": ("Windows 10 Home Single Language", "7HNRX-D7KGG-3K4RQ-4WPJ4-YTDFH"),
    "3": ("Windows 10 Pro", "VK7JG-NPHTM-C97JM-9MPGT-3V66T"),
    "4": ("Windows 10 Enterprise", "NPPR9-FWDCX-D2C8J-H872K-2YT43"),
}

INVALID_USER_CHARS = set('"/\\[]:;|=,+*?<>@')
RESERVED_USERS = {"administrator", "administrador", "guest", "convidado",
                  "defaultaccount", "wdagutilityaccount", "system"}


# ----------------------------------------------------------------------------
# Utilidades de XML
# ----------------------------------------------------------------------------
def prettify(elem):
    """Gera XML formatado com declaração utf-8."""
    rough = ET.tostring(elem, "utf-8")
    pretty = minidom.parseString(rough).toprettyxml(indent="  ")
    return pretty.replace('<?xml version="1.0" ?>',
                          '<?xml version="1.0" encoding="utf-8"?>')


# ----------------------------------------------------------------------------
# Geração de nomes e validações
# ----------------------------------------------------------------------------
def gerar_nome_computador():
    return "PC-" + "".join(random.choices(string.ascii_uppercase + string.digits, k=4))


def gerar_nome_usuario():
    letras = "".join(random.choices(string.ascii_uppercase, k=2))
    numeros = "".join(random.choices(string.digits, k=2))
    return f"User-{letras}{numeros}"


def validar_usuario(nome):
    if not nome or len(nome) > 20:
        return "O nome deve ter de 1 a 20 caracteres."
    if any(c in INVALID_USER_CHARS for c in nome):
        return 'O nome não pode conter: " / \\ [ ] : ; | = , + * ? < > @'
    if nome.endswith("."):
        return "O nome não pode terminar com ponto."
    if nome.lower() in RESERVED_USERS:
        return "Nome reservado pelo Windows."
    return None


def validar_computador(nome):
    if not re.fullmatch(r"[A-Za-z0-9-]{1,15}", nome or ""):
        return "Use 1 a 15 caracteres: letras, números e hífen."
    if nome.isdigit() or nome.startswith("-") or nome.endswith("-"):
        return "Não pode ser só números nem começar/terminar com hífen."
    return None


# ----------------------------------------------------------------------------
# Entrada de dados
# ----------------------------------------------------------------------------
def ask(prompt, default=None):
    sufixo = f" [{default}]" if default not in (None, "") else ""
    valor = input(f"{prompt}{sufixo}: ").strip()
    return valor if valor else (default or "")


def ask_yes_no(prompt, default=True):
    dica = "S/n" if default else "s/N"
    while True:
        v = input(f"{prompt} ({dica}): ").strip().lower()
        if not v:
            return default
        if v in ("s", "sim", "y", "yes"):
            return True
        if v in ("n", "nao", "não", "no"):
            return False
        print("  Responda com S ou N.")


def ask_choice(titulo, opcoes, default):
    print(titulo)
    for chave, rotulo in opcoes.items():
        print(f"  {chave}. {rotulo}")
    while True:
        v = ask("Escolha", default)
        if v in opcoes:
            return v
        print("  Opção inválida.")


def ask_int(prompt, default, minimo, maximo):
    while True:
        v = ask(prompt, str(default))
        try:
            n = int(v)
        except ValueError:
            print("  Digite um número inteiro.")
            continue
        if minimo <= n <= maximo:
            return n
        print(f"  Valor deve estar entre {minimo} e {maximo}.")


def ask_senha(rotulo, obrigatoria=False):
    while True:
        s1 = getpass.getpass(f"{rotulo}: ")
        if not s1:
            if obrigatoria:
                print("  A senha é obrigatória para esta conta.")
                continue
            return ""
        s2 = getpass.getpass("Confirme a senha: ")
        if s1 == s2:
            return s1
        print("  As senhas não coincidem.")


def ask_gb_opcional(prompt, minimo=40.0):
    while True:
        v = ask(prompt)
        if not v:
            return None
        try:
            gb = float(v.replace(",", "."))
        except ValueError:
            print("  Digite um número (ex.: 120).")
            continue
        if gb < minimo:
            print(f"  Mínimo recomendado para o Windows 10: {minimo:.0f} GB.")
            continue
        return gb


# ----------------------------------------------------------------------------
# Coleta de configurações
# ----------------------------------------------------------------------------
def coletar_configuracoes():
    print("=" * 80)
    print(" GERADOR DE AUTOUNATTEND.XML - WINDOWS 10 PT-BR (USUÁRIO PADRÃO)")
    print("=" * 80)

    # ---- Contas -------------------------------------------------------------
    print("\n=== CONTAS ===")
    while True:
        username = ask("Nome do usuário padrão (Enter = automático)") or gerar_nome_usuario()
        erro = validar_usuario(username)
        if not erro:
            break
        print(f"  ✗ {erro}")
    password = ask_senha("Senha do usuário padrão (Enter = sem senha)")

    admin_user, admin_pass = None, ""
    if ask_yes_no("Criar também uma conta Administrador local? (recomendado)", True):
        while True:
            admin_user = ask("Nome da conta Administrador", "Admin")
            erro = validar_usuario(admin_user)
            if erro:
                print(f"  ✗ {erro}")
            elif admin_user.lower() == username.lower():
                print("  ✗ Deve ser diferente do usuário padrão.")
            else:
                break
        admin_pass = ask_senha("Senha do Administrador (obrigatória)", obrigatoria=True)

    autologon = ask_yes_no("Logon automático do usuário padrão no primeiro boot?", True)

    organization = ask("Organização / Empresa", f"{username} Ltda")
    while True:
        computername = ask("Nome do computador (Enter = automático)", gerar_nome_computador())
        erro = validar_computador(computername)
        if not erro:
            break
        print(f"  ✗ {erro}")

    # ---- Sistema ------------------------------------------------------------
    print("\n=== SISTEMA ===")
    architecture = "amd64" if ask_choice(
        "Arquitetura:", {"1": "64 bits (amd64)", "2": "32 bits (x86)"}, "1") == "1" else "x86"
    timezone = TIMEZONE_PADRAO   # Brasília (sem pergunta ao usuário)
    rede = ask_choice("Perfil de rede inicial:",
                      {"1": "Pública (mais restritiva, recomendado)", "2": "Privada (Home)"}, "1")
    network_location = "Other" if rede == "1" else "Home"

    print("\nEdições do Windows 10:")
    ed = ask_choice("", {"1": "Home", "2": "Home Single Language",
                         "3": "Pro (recomendado)", "4": "Enterprise"}, "3")
    edition_name, product_key = EDITIONS[ed]

    # ---- Disco e partições --------------------------------------------------
    print("\n=== DISCO E PARTIÇÕES ===")
    disk_id = ask_int("Número do disco de destino (TODO o conteúdo será apagado)", 0, 0, 99)
    is_mbr = ask_choice("Particionamento:", {"1": "MBR (BIOS/Legacy)", "2": "GPT (UEFI)"}, "2") == "1"

    win_gb = ask_gb_opcional("Tamanho da partição Windows em GB (Enter = usar todo o disco)")

    create_data = False
    if win_gb is not None:
        create_data = ask_yes_no("Criar partição de Dados com o restante do disco?", True)
    else:
        print("  (Windows ocupará o disco todo; partição de Dados desativada.)")

    # Recovery
    recovery_mode = "none"
    if ask_yes_no("\nCriar partição Recovery (WinRE)?", True):
        opcoes_rec = {"1": "Depois da partição Windows, via SHRINK na etapa specialize (recomendado)"}
        if is_mbr:
            opcoes_rec["2"] = "Antes da partição Windows, criada pelo Setup (tipo 0x27)"
        rec = ask_choice("Posição da partição Recovery:", opcoes_rec, "1")
        recovery_mode = "shrink" if rec == "1" else "before"

    recovery_mb = 0
    if recovery_mode != "none":
        rec_min = RECOVERY_MB_MIN[architecture]
        recovery_mb = ask_int(f"Tamanho da Recovery em MB (mín. {rec_min}; padrão {rec_min})",
                              rec_min, rec_min, 4096)

    # ---- Ajustes opcionais --------------------------------------------------
    # Ajustes já definidos (sem perguntas ao usuário)
    long_paths = LONG_PATHS_PADRAO
    no_pwd_expiry = NO_PWD_EXPIRY_PADRAO
    prevent_encryption = PREVENT_ENCRYPTION_PADRAO

    return {
        "username": username, "password": password,
        "admin_user": admin_user, "admin_pass": admin_pass,
        "autologon": autologon,
        "computername": computername, "organization": organization,
        "architecture": architecture, "timezone": timezone,
        "network_location": network_location,
        "edition_name": edition_name, "product_key": product_key,
        "disk_id": disk_id, "is_mbr": is_mbr,
        "win_gb": win_gb, "create_data": create_data,
        "recovery_mode": recovery_mode, "recovery_mb": recovery_mb,
        "long_paths": long_paths, "no_pwd_expiry": no_pwd_expiry,
        "prevent_encryption": prevent_encryption,
    }


# ----------------------------------------------------------------------------
# Partições
# ----------------------------------------------------------------------------
def montar_particoes(cfg):
    """Lista de partições criadas pelo Setup (windowsPE). Order == PartitionID."""
    parts = []
    if cfg["is_mbr"]:
        parts.append({"type": "Primary", "size": "100", "label": "System", "active": "true"})
        if cfg["recovery_mode"] == "before":
            parts.append({"type": "Primary", "size": str(cfg["recovery_mb"]),
                          "label": "Recovery", "typeid": "0x27"})
    else:
        parts.append({"type": "EFI", "size": "100", "label": "System", "format": "FAT32"})
        parts.append({"type": "MSR", "size": "16"})

    win_mb = str(int(cfg["win_gb"] * 1024)) if cfg["win_gb"] else ""
    parts.append({"type": "Primary", "size": win_mb, "label": "Windows", "letter": "C"})

    if cfg["create_data"]:
        parts.append({"type": "Primary", "size": "", "label": "Dados", "letter": "D"})

    for i, p in enumerate(parts, 1):
        p["order"] = str(i)
    return parts


# ----------------------------------------------------------------------------
# Comandos da etapa specialize (RunSynchronous)
# ----------------------------------------------------------------------------
def _echo(arquivo, texto, primeiro=False):
    """cmd /c >arquivo echo texto  (redirecionamento no início evita ambiguidade)."""
    op = ">" if primeiro else ">>"
    return rf"cmd /c {op}{arquivo} echo {texto}"


def _escrever_script(arquivo, linhas, descricao):
    return [(_echo(arquivo, l, primeiro=(i == 0)), descricao) for i, l in enumerate(linhas)]


def comandos_recovery_shrink(cfg):
    """
    Cria a Recovery DEPOIS do Windows:
      1) shrink do C:  2) cria/formata partição  3) tipo + atributos
      4) copia Winre.wim, aponta o reagentc e habilita  5) remove a letra temporária
    Tudo é registrado em C:\\Windows\\Temp\\recovery-setup.log
    """
    n = cfg["recovery_mb"]
    L = RECOVERY_LETTER
    dp1, dp2 = rf"{TMP}\dp-recovery.txt", rf"{TMP}\dp-recovery-letra.txt"
    log = rf"{TMP}\recovery-setup.log"
    desc = "Recovery (shrink)"

    linhas = ["select volume c",
              f"shrink desired={n} minimum={n}",
              f"create partition primary size={n}",
              "format quick fs=ntfs label=Recovery"]
    if cfg["is_mbr"]:
        linhas.append("set id=27")
    else:
        linhas += [f"set id={RECOVERY_GUID}", "gpt attributes=0x8000000000000001"]
    linhas.append(f"assign letter={L}")

    c = []
    c += _escrever_script(dp1, linhas, desc + ": script diskpart")
    c.append((rf"cmd /c diskpart /s {dp1} >{log} 2>&1", desc + ": executar diskpart"))
    c.append((rf"cmd /c reagentc /disable >>{log} 2>&1", desc + ": desabilitar WinRE"))
    c.append((rf"cmd /c mkdir {L}:\Recovery\WindowsRE", desc + ": criar pasta"))
    c.append((rf"cmd /c if exist C:\Windows\System32\Recovery\Winre.wim "
              rf"xcopy /h /y /q C:\Windows\System32\Recovery\Winre.wim {L}:\Recovery\WindowsRE\ >>{log} 2>&1",
              desc + ": copiar Winre.wim"))
    c.append((rf"cmd /c reagentc /setreimage /path {L}:\Recovery\WindowsRE >>{log} 2>&1",
              desc + ": apontar imagem"))
    c.append((rf"cmd /c reagentc /enable >>{log} 2>&1", desc + ": habilitar WinRE"))
    c.append((rf"cmd /c reagentc /info >>{log} 2>&1", desc + ": registrar status"))
    c += _escrever_script(dp2, [f"select volume {L}", f"remove letter={L}"],
                          desc + ": script remover letra")
    c.append((rf"cmd /c diskpart /s {dp2} >>{log} 2>&1", desc + ": remover letra temporária"))
    return c


def comandos_limpeza_unattend(cfg):
    """Agenda (SYSTEM, no 1º logon) a exclusão das cópias do unattend.xml com senhas."""
    arq = rf"{SCRIPTS_DIR}\limpeza.cmd"
    desc = "Limpeza de credenciais"
    linhas = [
        "@echo off",
        r"del /f /q C:\Windows\Panther\unattend.xml",
        r"del /f /q C:\Windows\Panther\Unattend\unattend.xml",
        "schtasks /delete /tn LimpezaUnattend /f",
        rf"del /f /q {arq}",
    ]
    c = [(rf"cmd /c if not exist {SCRIPTS_DIR} mkdir {SCRIPTS_DIR}", desc + ": pasta")]
    c += _escrever_script(arq, linhas, desc + ": script")
    c.append((rf"schtasks /create /tn LimpezaUnattend /sc onlogon /ru SYSTEM /rl highest /f /tr {arq}",
              desc + ": tarefa agendada"))
    return c


def comandos_specialize(cfg):
    cmds = []
    if cfg["no_pwd_expiry"]:
        cmds.append(("net.exe accounts /maxpwage:UNLIMITED", "Desativar expiração de senha"))
    if cfg["long_paths"]:
        cmds.append((r'reg.exe add "HKLM\SYSTEM\CurrentControlSet\Control\FileSystem" '
                     r'/v LongPathsEnabled /t REG_DWORD /d 1 /f', "Habilitar caminhos longos"))
    if cfg["prevent_encryption"]:
        cmds.append((r'reg.exe add "HKLM\SYSTEM\CurrentControlSet\Control\BitLocker" '
                     r'/v PreventDeviceEncryption /t REG_DWORD /d 1 /f',
                     "Impedir criptografia automática"))
    if cfg["recovery_mode"] == "shrink":
        cmds += comandos_recovery_shrink(cfg)
    if cfg["password"] or cfg["admin_pass"]:
        cmds += comandos_limpeza_unattend(cfg)

    for path, _ in cmds:
        if len(path) > MAX_PATH_RUNSYNC:
            raise ValueError(f"Comando excede {MAX_PATH_RUNSYNC} caracteres ({len(path)}): {path}")
    return cmds


# ----------------------------------------------------------------------------
# Geração do XML
# ----------------------------------------------------------------------------
def generate_autounattend(cfg):
    unattend = ET.Element("unattend", {
        "xmlns": "urn:schemas-microsoft-com:unattend",
        "xmlns:wcm": "http://schemas.microsoft.com/WMIConfig/2002/State",
        "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance",
    })

    def component(parent, name):
        return ET.SubElement(parent, "component", {
            "name": name,
            "processorArchitecture": cfg["architecture"],
            "publicKeyToken": "31bf3856ad364e35",
            "language": "neutral",
            "versionScope": "nonSxS",
        })

    # ============================ windowsPE ================================
    pe = ET.SubElement(unattend, "settings", {"pass": "windowsPE"})
    intl = component(pe, "Microsoft-Windows-International-Core-WinPE")
    ET.SubElement(ET.SubElement(intl, "SetupUILanguage"), "UILanguage").text = "pt-BR"
    for tag in ("InputLocale", "SystemLocale", "UILanguage", "UserLocale"):
        ET.SubElement(intl, tag).text = "pt-BR"
    ET.SubElement(intl, "UILanguageFallback").text = "pt-BR"

    setup = component(pe, "Microsoft-Windows-Setup")

    disk_cfg = ET.SubElement(setup, "DiskConfiguration")
    disk = ET.SubElement(disk_cfg, "Disk", {"wcm:action": "add"})
    ET.SubElement(disk, "DiskID").text = str(cfg["disk_id"])
    ET.SubElement(disk, "WillWipeDisk").text = "true"
    create_parts = ET.SubElement(disk, "CreatePartitions")
    modify_parts = ET.SubElement(disk, "ModifyPartitions")

    install_partition = None
    modify_order = 1
    for p in montar_particoes(cfg):
        cp = ET.SubElement(create_parts, "CreatePartition", {"wcm:action": "add"})
        ET.SubElement(cp, "Order").text = p["order"]
        ET.SubElement(cp, "Type").text = p["type"]
        if p.get("size"):
            ET.SubElement(cp, "Size").text = p["size"]
        else:
            ET.SubElement(cp, "Extend").text = "true"

        if p["type"] == "MSR":          # MSR não é formatada
            continue

        mp = ET.SubElement(modify_parts, "ModifyPartition", {"wcm:action": "add"})
        ET.SubElement(mp, "Order").text = str(modify_order)
        ET.SubElement(mp, "PartitionID").text = p["order"]
        ET.SubElement(mp, "Format").text = p.get("format", "NTFS")
        ET.SubElement(mp, "Label").text = p["label"]
        if p.get("letter"):
            ET.SubElement(mp, "Letter").text = p["letter"]
        if p.get("active"):
            ET.SubElement(mp, "Active").text = p["active"]
        if p.get("typeid"):
            ET.SubElement(mp, "TypeID").text = p["typeid"]
        if p["label"] == "Windows":
            install_partition = p["order"]
        modify_order += 1

    ET.SubElement(disk_cfg, "WillShowUI").text = "OnError"

    image = ET.SubElement(ET.SubElement(setup, "ImageInstall"), "OSImage")
    meta = ET.SubElement(ET.SubElement(image, "InstallFrom"), "MetaData", {"wcm:action": "add"})
    ET.SubElement(meta, "Key").text = "/IMAGE/NAME"
    ET.SubElement(meta, "Value").text = cfg["edition_name"]
    install_to = ET.SubElement(image, "InstallTo")
    ET.SubElement(install_to, "DiskID").text = str(cfg["disk_id"])
    ET.SubElement(install_to, "PartitionID").text = install_partition
    ET.SubElement(image, "WillShowUI").text = "OnError"

    user_data = ET.SubElement(setup, "UserData")
    pk = ET.SubElement(user_data, "ProductKey")
    ET.SubElement(pk, "Key").text = cfg["product_key"]
    ET.SubElement(pk, "WillShowUI").text = "OnError"
    ET.SubElement(user_data, "AcceptEula").text = "true"
    ET.SubElement(setup, "UseConfigurationSet").text = "false"

    # ============================= specialize ==============================
    spec = ET.SubElement(unattend, "settings", {"pass": "specialize"})

    shell_spec = component(spec, "Microsoft-Windows-Shell-Setup")
    ET.SubElement(shell_spec, "ComputerName").text = cfg["computername"]
    ET.SubElement(shell_spec, "RegisteredOrganization").text = cfg["organization"]
    ET.SubElement(shell_spec, "RegisteredOwner").text = cfg["username"]
    ET.SubElement(shell_spec, "TimeZone").text = cfg["timezone"]

    cmds = comandos_specialize(cfg)
    if cmds:
        deploy = component(spec, "Microsoft-Windows-Deployment")
        run_sync = ET.SubElement(deploy, "RunSynchronous")
        for order, (path, desc) in enumerate(cmds, 1):
            c = ET.SubElement(run_sync, "RunSynchronousCommand", {"wcm:action": "add"})
            ET.SubElement(c, "Order").text = str(order)
            ET.SubElement(c, "Path").text = path
            if desc:
                ET.SubElement(c, "Description").text = desc

    # ============================ oobeSystem ===============================
    oobe_pass = ET.SubElement(unattend, "settings", {"pass": "oobeSystem"})
    intl2 = component(oobe_pass, "Microsoft-Windows-International-Core")
    for tag in ("InputLocale", "SystemLocale", "UILanguage", "UserLocale"):
        ET.SubElement(intl2, tag).text = "pt-BR"
    ET.SubElement(intl2, "UILanguageFallback").text = "pt-BR"

    shell = component(oobe_pass, "Microsoft-Windows-Shell-Setup")

    if cfg["autologon"]:
        auto = ET.SubElement(shell, "AutoLogon")
        if cfg["password"]:
            pw = ET.SubElement(auto, "Password")
            ET.SubElement(pw, "Value").text = cfg["password"]
            ET.SubElement(pw, "PlainText").text = "true"
        ET.SubElement(auto, "Enabled").text = "true"
        ET.SubElement(auto, "Username").text = cfg["username"]
        ET.SubElement(auto, "LogonCount").text = "1"

    oobe = ET.SubElement(shell, "OOBE")
    for k, v in (("HideEULAPage", "true"),
                 ("HideLocalAccountScreen", "true"),
                 ("HideOEMRegistrationScreen", "true"),
                 ("HideOnlineAccountScreens", "true"),
                 ("HideWirelessSetupInOOBE", "true"),
                 ("NetworkLocation", cfg["network_location"]),
                 ("ProtectYourPC", "3")):
        ET.SubElement(oobe, k).text = v

    local = ET.SubElement(ET.SubElement(shell, "UserAccounts"), "LocalAccounts")

    def add_account(name, group, password):
        acc = ET.SubElement(local, "LocalAccount", {"wcm:action": "add"})
        ET.SubElement(acc, "Name").text = name
        ET.SubElement(acc, "DisplayName").text = name
        ET.SubElement(acc, "Group").text = group
        if password:
            pw = ET.SubElement(acc, "Password")
            ET.SubElement(pw, "Value").text = password
            ET.SubElement(pw, "PlainText").text = "true"

    if cfg["admin_user"]:
        add_account(cfg["admin_user"], "Administrators", cfg["admin_pass"])
    add_account(cfg["username"], "Users", cfg["password"])

    return unattend


# ----------------------------------------------------------------------------
# Resumo e saída
# ----------------------------------------------------------------------------
def imprimir_resumo(cfg):
    print("\n" + "=" * 80)
    print("RESUMO DA CONFIGURAÇÃO")
    print("=" * 80)
    print(f"Usuário padrão : {cfg['username']} (grupo Users)"
          f"{'' if cfg['password'] else '  ⚠ SEM SENHA'}")
    print(f"Administrador  : {cfg['admin_user'] or 'não criado  ⚠ sistema ficará sem admin local'}")
    print(f"Computador     : {cfg['computername']}   Empresa: {cfg['organization']}")
    print(f"Edição         : {cfg['edition_name']} ({cfg['architecture']})")
    print(f"Disco          : {cfg['disk_id']}  ({'MBR' if cfg['is_mbr'] else 'GPT'})  ⚠ SERÁ APAGADO")
    print("Partições (Setup):")
    for p in montar_particoes(cfg):
        tam = f"{p['size']} MB" if p.get("size") else "restante"
        print(f"  {p['order']}. {p.get('label', p['type']):10} {tam}")
    if cfg["recovery_mode"] == "shrink":
        print(f"  +  Recovery   {cfg['recovery_mb']} MB  → criada após o Windows (shrink no specialize)")
    print(f"Fuso horário   : {cfg['timezone']}")


def main():
    random.seed()
    try:
        cfg = coletar_configuracoes()
        imprimir_resumo(cfg)
        if not ask_yes_no("\nConfirmar e gerar autounattend.xml?", True):
            print("Operação cancelada.")
            return
        xml = prettify(generate_autounattend(cfg))
    except KeyboardInterrupt:
        print("\nCancelado.")
        sys.exit(1)
    except ValueError as e:
        print(f"\n✗ Erro: {e}")
        sys.exit(1)

    filename = "autounattend.xml"      # nome exigido pelo Windows Setup
    if os.path.exists(filename):
        backup = f"autounattend-{datetime.now():%Y%m%d-%H%M%S}.xml.bak"
        os.replace(filename, backup)
        print(f"Arquivo anterior renomeado para {backup}")

    with open(filename, "w", encoding="utf-8", newline="\n") as f:
        f.write(xml)
    minidom.parse(filename)            # valida se o XML está bem formado

    print(f"\n✅ Arquivo gerado: {os.path.abspath(filename)}")
    print("   Copie para a RAIZ do pendrive de instalação.")
    print("   ⚠ Contém senhas em texto puro: não compartilhe e apague após o uso.")
    print("   ⚠ O disco de destino será apagado sem confirmação. Teste antes em uma VM.")


if __name__ == "__main__":
    main()
